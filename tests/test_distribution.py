# Copyright (c) 2022, National Technology & Engineering Solutions of Sandia,
# LLC (NTESS). Under the terms of Contract DE-NA0003525 with NTESS, the U.S.
# Government retains certain rights in this software.
#
# This software is released under the BSD 3-clause license. See LICENSE file
# for more details.

import os
from argparse import ArgumentParser

import manager.manager_cmds.distribution as distribution
import pytest

import spack
import spack.cmd.bootstrap as test_bootstrap_parse
import spack.cmd.buildcache as test_buildcache_parse
import spack.cmd.mirror as test_mirror_parse
import spack.config
import spack.environment
import spack.extensions
import spack.solver.asp
import spack.spec
import spack.util.spack_yaml

try:
    from spack.active_environment import active_environment as active_environment
except ImportError:
    active_environment = spack.environment.active_environment


def create_spack_manifest(path, specs=None, extra_data=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not specs:
        specs = []
    data = {"specs": specs}
    if extra_data:
        data.update(extra_data)
    data = {"spack": data}

    with open(path, "w") as outf:
        spack.util.spack_yaml.dump(data, outf, default_flow_style=False)
    return data


def create_package_manifest(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"packages": {"all": {"providers": {"mpi": ["openmpi"]}}}}
    with open(path, "w") as outf:
        spack.util.spack_yaml.dump(data, outf, default_flow_style=False)
    return data


def create_extension(extension_name):
    content = """\
def test(parser, args):
    return None
"""
    extension_file = os.path.join(extension_name, "test.py")
    os.makedirs(os.path.dirname(extension_file))
    with open(extension_file, "w") as f:
        f.write(content)


def create_repo(path):
    os.makedirs(path)
    data = {"repo": {"namespace": os.path.basename(path)}}
    with open(os.path.join(path, "repo.yaml"), "w") as f:
        spack.util.spack_yaml.dump(data, f, default_flow_style=False)
    package = os.path.join(path, "packages", "test")
    os.makedirs(package)
    package_content = """\
from spack.package import *

class Test(Package):
    pass
"""
    with open(os.path.join(package, "package.py"), "w") as f:
        f.write(package_content)


def get_manifest(env):
    manifest = os.path.join(env.path, "spack.yaml")
    with open(manifest) as f:
        return spack.util.spack_yaml.load(f)


def test_is_match():
    """
    This test verifies that the `is_match` function correctly identifies whether a given file
    path matches any of the specified glob patterns. The patterns used in this test file
    extensions and a directory pattern.
    """
    patterns = ["*.yaml", "*.yml", "yaml/*"]
    assert distribution.is_match("file.yaml", patterns)
    assert distribution.is_match("file.yml", patterns)
    assert distribution.is_match("yaml/file.txt", patterns)
    assert not distribution.is_match("file.txt", patterns)
    assert not distribution.is_match("/foo/yaml/file.py", patterns)


def test_copy_files_excluding_pattern(tmpdir):
    """
    Test the recursive copying of files from a source directory to a destination directory,
    excluding files and directories that match specified patterns.

    This test creates a temporary directory structure with several files, and multiple levels
    then invokes the `copy_files_excluding_pattern` function to copy files from the source
    directory to the destination directory while ignoring files and directories that match the
    provided exclusion patterns.
    """
    root = os.path.join(tmpdir.strpath, "foo")
    paths = [
        os.path.join(root, "bar", "file.txt"),
        os.path.join(root, "bar", "bad.txt"),
        os.path.join(root, "baz", "file.txt"),
        os.path.join(root, "bing", "bang", "bad.txt"),
        os.path.join(root, "bing", "file.txt"),
    ]
    for p in paths:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("content")

    dest = os.path.join(tmpdir.strpath, "dest")
    ignore = ["bar/bad.txt", "bing/bang/*"]
    distribution.copy_files_excluding_pattern(root, dest, ignore)

    results = []
    for _, _, files in os.walk(dest):
        assert "bad.txt" not in files
        results.extend(files)
    assert len(results) == 3


def test_copy_files_excluding_pattern_with_overriding_include_pattern(tmpdir):
    """
    Test the recursive copying of files from a source directory to a destination directory,
    without excluding files that have been explicitly requested.

    This test creates a temporary directory structure with several files, and multiple levels
    then invokes the `copy_files_excluding_pattern` function to copy files from the source
    directory to the destination directory while ignoring files and directories that match the
    provided exclusion patterns.
    """
    root = os.path.join(tmpdir.strpath, "foo")
    paths = [
        os.path.join(root, "bar", "file.txt"),
        os.path.join(root, "bar", "bad.txt"),
        os.path.join(root, "baz", "file.txt"),
        os.path.join(root, "bing", "bang", "bad.txt"),
        os.path.join(root, "bing", "bang", "bong", "good.txt"),
        os.path.join(root, "bing", "file.txt"),
    ]
    for p in paths:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("content")

    dest = os.path.join(tmpdir.strpath, "dest")
    ignore = ["bar/bad.txt", "bing/bang/*"]
    include = ["bing/bang/bong*"]
    distribution.copy_files_excluding_pattern(root, dest, ignore, include)

    results = []
    for _, _, files in os.walk(dest):
        assert "bad.txt" not in files
        results.extend(files)
    assert len(results) == 4


def test_remove_by_pattern(tmpdir):
    """
    Test the removal of all files/dirs from a higherarchy that match a passed glob pattern.
    """
    root = os.path.join(tmpdir.strpath, "foo")
    good = [
        os.path.join(root, "bar", "file.txt"),
        os.path.join(root, "bar", "bong", "bad.txt"),
        os.path.join(root, "baz", "file.txt"),
    ]

    bad_root = os.path.join(root, "bing")
    bad = [os.path.join(bad_root, "bang", "bad.txt"), os.path.join(bad_root, "bing", "file.txt")]

    for p in good + bad:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("content")

    distribution.remove_by_pattern(f"{bad_root}/*", [])

    for bad_p in bad:
        assert not os.path.isfile(bad_p)
    for good_p in good:
        assert os.path.isfile(good_p)
    assert os.path.isdir(bad_root)


def test_remove_by_pattern_with_overriding_includes(tmpdir):
    """
    Test the removal of all files/dirs from a higherarchy that match a passed glob pattern,
    but assert that any files specifeid in the include pattern do not get removed.
    """
    root = os.path.join(tmpdir.strpath, "foo")
    bad_root = os.path.join(root, "bing")
    bad = [os.path.join(bad_root, "bang", "bad.txt"), os.path.join(bad_root, "bing", "file.txt")]

    good = [
        os.path.join(root, "bar", "file.txt"),
        os.path.join(root, "bar", "bong", "bad.txt"),
        os.path.join(root, "baz", "file.txt"),
        os.path.join(bad_root, "good", "file.txt"),
    ]

    for p in good + bad:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("content")

    distribution.remove_by_pattern(f"{bad_root}/*", [f"{bad_root}/good*"])

    for bad_p in bad:
        assert not os.path.isfile(bad_p)
    for good_p in good:
        assert os.path.isfile(good_p)
    assert os.path.isdir(bad_root)


def test_get_env_as_dict(tmpdir):
    """
    This test verifies that the `get_env_as_dict` returns the contents of a
    valid spack manifest file in dictionary form.
    """
    manifest = os.path.join(tmpdir.strpath, "env", "spack.yaml")
    data = create_spack_manifest(manifest)

    env = spack.environment.environment_from_name_or_dir(os.path.dirname(manifest))
    assert distribution.get_env_as_dict(env) == data


def test_get_valid_env_scopes(tmpdir):
    """
    This test verifies that `valid_env_scopes` returns a resonable set of
    spack config scopes. `valid_env_scopes` defines the possible set of scopes
    from which the distribution module expects to grab data
    (the environemnt and any included scope)
    """
    manifest = os.path.join(tmpdir.strpath, "env", "spack.yaml")
    packages = os.path.join(tmpdir.strpath, "dir", "packages.yaml")

    extra_data = {"include": [os.path.dirname(packages)]}
    create_spack_manifest(manifest, extra_data=extra_data)
    create_package_manifest(packages)

    env = spack.environment.environment_from_name_or_dir(os.path.dirname(manifest))
    with env:
        scope_names = distribution.valid_env_scopes(env)
    assert len(scope_names) == 2


def test_get_valid_env_scopes_escape_chars(tmpdir):
    """
    Regression test: valid_env_scopes should match an environment scope even
    when env.name contains regex-special characters.
    """
    env_dir = os.path.join(tmpdir.strpath, "escape_char+_-=/*!~", "environment")
    manifest = os.path.join(env_dir, "spack.yaml")

    create_spack_manifest(manifest)

    env = spack.environment.environment_from_name_or_dir(os.path.dirname(manifest))
    with env:
        scope_names = distribution.valid_env_scopes(env)

    assert f"env:{env.name}" in scope_names


class MockArgs:
    def __init__(self, source=False, binary=False):
        self.source_only = source
        self.binary_only = binary


class MockSpec:
    def __init__(self, name, status, dependencies=None):
        self.name = name
        self.status = status
        self._dependencies = dependencies or []

    def install_status(self):
        return self.status

    def dependencies(self, *args, **kwargs):
        return self._dependencies


def init_test_environment(tmp_dir_path):
    manifest = os.path.join(tmp_dir_path, "base-env", "spack.yaml")
    create_spack_manifest(manifest)
    env = spack.environment.Environment(os.path.dirname(manifest))
    root = os.path.join(tmp_dir_path, "root")
    return distribution.DistributionPackager(env, root), root, env


class MockEnv:
    def __init__(self, specs):
        self.specs = [(x, f"{x}.concrete") for x in specs]

    def concretized_specs(self):
        return self.specs


def test_is_installed_true():
    """
    This test verifies that `is_installed` returns False if a package reports its
    status as something other than missing or absent.
    """
    spec = MockSpec("hdf5", "fake_valid_status")
    result = distribution.is_installed(spec, status_fn=MockSpec.install_status)
    assert result


def test_is_installed_missing():
    """
    This test verifies that `is_installed` returns False if a package reports
    its status as missing.
    """
    spec = MockSpec("hdf5", spack.spec.InstallStatus.missing)
    result = distribution.is_installed(spec, status_fn=MockSpec.install_status)
    assert not result


def test_is_installed_absent():
    """
    This test verifies that `is_installed` returns False if a package reports
    its status as absent.
    """
    spec = MockSpec("hdf5", spack.spec.InstallStatus.absent)
    result = distribution.is_installed(spec, status_fn=MockSpec.install_status)
    assert not result


def test_is_installed_missing_dependency():
    """
    This test verifies that `is_installed` returns False if a package is installed but its
    depenency is missing.
    """
    deps = [
        MockSpec("a", spack.spec.InstallStatus.installed),
        MockSpec("b", spack.spec.InstallStatus.missing),
    ]
    spec = MockSpec("hdf5", spack.spec.InstallStatus.installed, dependencies=deps)
    result = distribution.is_installed(spec, status_fn=MockSpec.install_status)
    assert not result


def test_correct_mirror_args_does_not_modify_args_when_source_only(monkeypatch):
    """
    This test verifies that `correct_mirror_args` does nothing if source_only was requested.
    """
    args = MockArgs(source=True)
    env = MockEnv(["hdf5"])

    assert args.source_only
    assert not args.binary_only
    monkeypatch.setattr(distribution, "is_installed", lambda x: False)
    distribution.correct_mirror_args(env, args)
    assert args.source_only
    assert not args.binary_only


def test_correct_mirror_args_sets_source_only_if_no_concretized_specs_in_env():
    """
    This test verifies that `correct_mirror_args` reverts to source_only if binaries aren't in env.
    """
    args = MockArgs()
    env = MockEnv([])
    assert not args.source_only
    assert not args.binary_only
    distribution.correct_mirror_args(env, args)
    assert args.source_only
    assert not args.binary_only


def test_correct_mirror_args_sets_source_only_if_install_not_verified(monkeypatch):
    """
    This test verifies that `correct_mirror_args` reverts to source_only if binaries aren't
    verified as correct.
    """
    args = MockArgs()
    env = MockEnv(["hdf5.error"])

    assert not args.source_only
    assert not args.binary_only
    monkeypatch.setattr(distribution, "is_installed", lambda x: False)
    distribution.correct_mirror_args(env, args)
    assert args.source_only
    assert not args.binary_only


def test_correct_mirror_args_does_no_modification_if_install_verified(monkeypatch):
    """
    This test verifies that `correct_mirror_args` does nothing if binaries exist.
    """
    args = MockArgs()
    env = MockEnv(["hdf5.valid"])

    assert not args.source_only
    assert not args.binary_only
    monkeypatch.setattr(distribution, "is_installed", lambda x: True)
    distribution.correct_mirror_args(env, args)
    assert not args.source_only
    assert not args.binary_only


def test_correct_mirror_args_does_errors_if_binary_only_but_no_binaries_exist(monkeypatch):
    """
    This test verifies that `correct_mirror_args` errors out if binary_only
    is True and source_only gets defaulted to True.
    """
    args = MockArgs(binary=True)
    env = MockEnv(["hdf5.error"])

    assert not args.source_only
    assert args.binary_only

    monkeypatch.setattr(distribution, "is_installed", lambda x: False)
    with pytest.raises(SystemExit):
        distribution.correct_mirror_args(env, args)


def test_DistributionPackager_init_distro_dir(tmpdir):
    """
    This test verifies that `init_distro_dir` correctly creates a directory
    for the distribution to be packaged. If the directory already exists,
    the test asserts that the contents are wiped and the directory is re-created.
    """
    root = os.path.join(tmpdir.strpath, "root")

    pkgr = distribution.DistributionPackager(None, root)
    assert not os.path.isdir(root)
    pkgr.init_distro_dir()
    assert os.path.isdir(root)
    test_file = os.path.join(root, "test")
    with open(test_file, "w") as outf:
        outf.write("content")
    assert os.path.isfile(test_file)
    pkgr.init_distro_dir()
    assert not os.path.isfile(test_file)


def get_fake_concretize_env(path):
    class MockEnv(spack.environment.Environment):
        def concretize(self, *args, **kwargs):
            os.makedirs(os.path.join(self.path, ".spack-env"), exist_ok=True)
            with open(os.path.join(self.path, "spack.lock"), "w") as f:
                f.write("content")

        def write(self, *args, **kwargs):
            pass

    return MockEnv(path)


def test_DistributionPackager_filter_exclude_configs_no_excludes(tmpdir):
    """
    This test verifies that `filter_exclude_configs` does not modify the existing
    environment when no excludes are passed.
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(root, "environment", "spack.yaml")
    extra_data = {"packages": {"gcc": {"require": ["@1.2.3"]}}}
    create_spack_manifest(manifest, extra_data=extra_data)
    env_dir = os.path.dirname(manifest)
    env = get_fake_concretize_env(env_dir)

    pkgr = distribution.DistributionPackager(None, root)
    pkgr._env = env
    pkgr.filter_exclude_configs()

    content = get_manifest(pkgr.env)
    assert "packages" in content["spack"]
    assert "specs" in content["spack"]


def test_DistributionPackager_filter_exclude_configs_with_excludes_file(tmpdir):
    """
    This test verifies that `filter_exclude_configs` correctly modifies the environment
    when an exclude file is passed.
    """
    root = os.path.join(tmpdir.strpath, "root")
    exclude_dir = os.path.join(tmpdir.strpath, "excludes")
    exclude_file = os.path.join(exclude_dir, "packages.yaml")
    os.makedirs(exclude_dir)
    data = {"excludes": ["packages:gcc"]}
    with open(exclude_file, "w") as outf:
        spack.util.spack_yaml.dump(data, outf, default_flow_style=False)
    manifest = os.path.join(root, "environment", "spack.yaml")
    extra_data = {"packages": {"gcc": {"require": ["@1.2.3"]}}}
    create_spack_manifest(manifest, extra_data=extra_data)
    env_dir = os.path.dirname(manifest)
    env = get_fake_concretize_env(env_dir)

    pkgr = distribution.DistributionPackager(None, root, exclude_file=exclude_file)
    pkgr._env = env
    pkgr.filter_exclude_configs()

    content = get_manifest(pkgr.env)
    with pytest.raises(KeyError):
        assert not content["spack"]["packages"]["gcc"]
    assert "packages" in content["spack"]
    assert "specs" in content["spack"]


def test_DistributionPackager_filter_exclude_configs_with_excludes_config_and_file(tmpdir):
    """
    This test verifies that `filter_exclude_configs` correctly modifies the environment
    when an exclude config section and file is passed.
    """
    root = os.path.join(tmpdir.strpath, "root")
    exclude_dir = os.path.join(tmpdir.strpath, "excludes")
    exclude_file = os.path.join(exclude_dir, "packages.yaml")
    os.makedirs(exclude_dir)
    data = {"excludes": ["packages:gcc"]}
    with open(exclude_file, "w") as outf:
        spack.util.spack_yaml.dump(data, outf, default_flow_style=False)
    manifest = os.path.join(root, "environment", "spack.yaml")
    extra_data = {"packages": {"gcc": {"require": ["@1.2.3"]}}}
    extra_data_2 = {"env_vars": {"set": {"TEST_ENV_VARS": "123456"}}}
    extra_data_3 = {"env_vars": {"set": {"TEST_ENV_VARS_2": "123456"}}}
    combined_data = extra_data.copy()
    combined_data.update(extra_data_2)
    combined_data.update(extra_data_3)
    create_spack_manifest(manifest, extra_data=combined_data)
    env_dir = os.path.dirname(manifest)
    env = get_fake_concretize_env(env_dir)

    pkgr = distribution.DistributionPackager(
        None,
        root,
        exclude_configs=["env_vars:set:TEST_ENV_VARS", "env_vars:set:TEST_ENV_VARS_2"],
        exclude_file=exclude_file,
    )
    pkgr._env = env
    pkgr.filter_exclude_configs()

    content = get_manifest(pkgr.env)
    with pytest.raises(KeyError):
        assert not content["spack"]["packages"]["gcc"]
    with pytest.raises(KeyError):
        assert not content["spack"]["env_vars"]["set"]["TEST_ENV_VARS"]
    with pytest.raises(KeyError):
        assert not content["spack"]["env_vars"]["set"]["TEST_ENV_VARS_2"]
    assert "packages" in content["spack"]
    assert "env_vars" in content["spack"]
    assert "specs" in content["spack"]


def test_DistributionPackager_filter_exclude_configs_with_excludes_config(tmpdir):
    """
    This test verifies that `filter_exclude_configs` correctly modifies the environment
    when an exclude config section passed.
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(root, "environment", "spack.yaml")
    extra_data = {"packages": {"gcc": {"require": ["@1.2.3"]}}}
    extra_data_2 = {"env_vars": {"set": {"TEST_ENV_VARS": "123456"}}}
    combined_data = extra_data.copy()
    combined_data.update(extra_data_2)
    create_spack_manifest(manifest, extra_data=combined_data)
    env_dir = os.path.dirname(manifest)
    env = get_fake_concretize_env(env_dir)

    pkgr = distribution.DistributionPackager(
        None, root, exclude_configs=["env_vars:set:TEST_ENV_VARS"]
    )
    pkgr._env = env
    pkgr.filter_exclude_configs()

    content = get_manifest(pkgr.env)
    assert extra_data["packages"] == content["spack"]["packages"]
    with pytest.raises(KeyError):
        assert not content["spack"]["env_vars"]["set"]["TEST_ENV_VARS"]
    assert "packages" in content["spack"]
    assert "specs" in content["spack"]


def test_concretize(tmpdir):
    """
    This test verifies that `concretize` method calls env.concretize() on the
    environment being created.
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(root, "environment", "spack.yaml")
    create_spack_manifest(manifest)
    env_dir = os.path.dirname(manifest)
    env = get_fake_concretize_env(env_dir)

    pkgr = distribution.DistributionPackager(None, root)
    pkgr._env = env

    pkgr.concretize()
    lockfile = os.path.join(env_dir, "spack.lock")
    assert os.path.isfile(lockfile)
    with pkgr.env:
        assert spack.config.CONFIG.get("concretizer:concretization_cache:enable") is False


def test_DistributionPackager_contains_only_nfs_file(tmpdir):
    nfs_only_dir = os.path.join(tmpdir.strpath, "nfs_only")
    os.makedirs(nfs_only_dir)
    with open(os.path.join(nfs_only_dir, ".nfs000000000001"), "w") as out:
        out.write("temp")
    with open(os.path.join(nfs_only_dir, ".nfs000000000002"), "w") as out:
        out.write("temp2")

    assert distribution.contains_only_nfs_file(nfs_only_dir) is True

    mixed_dir = os.path.join(tmpdir.strpath, "mixed")
    os.makedirs(mixed_dir)
    with open(os.path.join(mixed_dir, ".nfs000000000003"), "w") as out:
        out.write("temp")
    with open(os.path.join(mixed_dir, "real_file.txt"), "w") as out:
        out.write("real")

    assert distribution.contains_only_nfs_file(mixed_dir) is False


def test_DistributionPackager_remove_unwanted_artifacts(tmpdir, monkeypatch):
    """
    This test verifies that `remove_unwanted_artifacts` removes files
    created by concretizing the environment.
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(root, "environment", "spack.yaml")
    create_spack_manifest(manifest)
    env_dir = os.path.dirname(manifest)
    env = get_fake_concretize_env(env_dir)

    pkgr = distribution.DistributionPackager(None, root)
    pkgr._env = env
    pkgr.concretize()
    assert len(os.listdir(env_dir)) == 3
    bad_file = os.path.join(pkgr.spack_dir, "foo", "aFile")
    good_file = os.path.join(pkgr.spack_dir, "foo", "bFile")
    os.makedirs(os.path.dirname(bad_file))
    with open(bad_file, "w") as out:
        out.write("acontent")
    with open(good_file, "w") as out:
        out.write("bcontent")
    monkeypatch.setattr(distribution, "SPACK_USER_EXCLUDE_PATTERNS", ["foo/*"])
    monkeypatch.setattr(distribution, "SPACK_USER_INCLUDE_PATTERNS", ["foo/bFile"])
    pkgr.remove_unwanted_artifacts()

    env_assets = os.listdir(env_dir)
    assert len(env_assets) == 1
    assert "spack.yaml" in env_assets
    assert not os.path.isfile(bad_file)
    assert os.path.isfile(good_file)


def test_contains_only_nfs_file_true(tmpdir):
    path = os.path.join(tmpdir.strpath, "nfs_only")
    os.makedirs(path)

    with open(os.path.join(path, ".nfs000000000001"), "w") as out:
        out.write("busy")
    with open(os.path.join(path, ".nfs000000000002"), "w") as out:
        out.write("busy2")

    assert distribution.contains_only_nfs_file(path) is True


def test_contains_only_nfs_file_false(tmpdir):
    path = os.path.join(tmpdir.strpath, "mixed")
    os.makedirs(path)

    with open(os.path.join(path, ".nfs000000000001"), "w") as out:
        out.write("busy")
    with open(os.path.join(path, "real_file.txt"), "w") as out:
        out.write("real")

    assert distribution.contains_only_nfs_file(path) is False


def test_DistributionPackager_configure_includes(tmpdir):
    """
    This test verifies that `configure_includes` copies a directory of
    yaml files to be included in the environment into the environment
    being created and adds a relative path to the copied directory to
    the spack.yaml that is being constructed.
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest)
    env = spack.environment.Environment(os.path.dirname(manifest))

    includes_dir = os.path.join(tmpdir.strpath, "includes")
    includes = os.path.join(includes_dir, "packages.yaml")
    create_package_manifest(includes)
    pkgr = distribution.DistributionPackager(env, root, includes=includes_dir)

    content = get_manifest(pkgr.env)
    copied_includes = os.path.join(root, "includes", "packages.yaml")
    assert "include" not in content["spack"]
    assert not os.path.isfile(copied_includes)

    pkgr.configure_includes()
    new_content = get_manifest(pkgr.env)

    assert "include" in new_content["spack"]
    assert os.path.isfile(copied_includes)


def test_DistributionPackager_configure_specs(tmpdir):
    """
    This test verifies that `configure_specs` adds all specs in the current
    environment to the environment being created
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    specs = ["zlib"]
    create_spack_manifest(manifest, specs=specs)
    env = spack.environment.Environment(os.path.dirname(manifest))

    pkgr = distribution.DistributionPackager(env, root)

    assert pkgr.env.user_specs.specs_as_yaml_list == []
    pkgr.configure_specs()
    assert pkgr.env.user_specs.specs_as_yaml_list == specs


def test_DistributionPackager_copy_extensions_files(tmpdir, monkeypatch):
    """
    This test verifies that `copy_extensions_files` creates file assocated
    with the correct extensions path
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    extensions = [
        os.path.join(root, "extensions", "spack-extensiona"),
        os.path.join(root, "extensions", "spack-extensionb"),
    ]
    expected_extension_path = os.path.join(tmpdir.strpath, "extensions")
    for ext in extensions:
        create_extension(ext)

    monkeypatch.setattr(spack.extensions, "get_extension_paths", lambda: extensions)
    create_spack_manifest(manifest)
    env = spack.environment.Environment(os.path.dirname(manifest))
    pkgr = distribution.DistributionPackager(env, root)
    monkeypatch.setattr(pkgr, "extensions", expected_extension_path)
    pkgr.copy_extensions_files()

    assert os.path.isdir(expected_extension_path)
    assert os.path.isdir(os.path.join(expected_extension_path, "spack-extensiona"))
    assert os.path.isdir(os.path.join(expected_extension_path, "spack-extensionb"))
    assert os.path.isfile(os.path.join(expected_extension_path, "spack-extensiona", "test.py"))
    assert os.path.isfile(os.path.join(expected_extension_path, "spack-extensionb", "test.py"))


def test_DistributionPackager_configure_repos(tmpdir):
    """
    This test verifies that `configure_repos` copies all package repositories defined in
    the environment into the environment being created and adds a relative path to the
    copied repositories to the spack.yaml that is being constructed.
    """
    package_repo = os.path.join(tmpdir.strpath, "mock_repo")
    create_repo(package_repo)

    package_repo2 = os.path.join(tmpdir.strpath, "mock_repo2")
    create_repo(package_repo2)

    data = spack.util.spack_yaml.syaml_dict()
    data["mock_repo"] = package_repo
    data["mock_repo2"] = package_repo2

    extra_data = {"repos": data}
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest, extra_data=extra_data)
    env = spack.environment.Environment(os.path.dirname(manifest))

    root = os.path.join(tmpdir.strpath, "root")
    pkgr = distribution.DistributionPackager(env, root)

    expected_repo_dir = os.path.join(pkgr.package_repos, os.path.basename(package_repo))
    initial_config = get_manifest(pkgr.env)
    assert not os.path.isdir(expected_repo_dir)
    assert "repos" not in initial_config["spack"]
    pkgr.configure_package_repos()
    result_config = get_manifest(pkgr.env)
    assert os.path.isdir(expected_repo_dir)
    assert "repos" in result_config["spack"]

    expected = spack.util.spack_yaml.syaml_dict()
    for key, val in data.items():
        expected[key] = f"../{os.path.basename(pkgr.package_repos)}/{os.path.basename(val)}"

    assert expected == result_config["spack"]["repos"]


def test_DistributionPackager_configure_spack_repos(tmpdir):
    """
    The packed repositories are also written to the bundled Spack's defaults scope
    (spack/etc/spack/defaults/repos.yaml), with paths relative to that file: bootstrapping
    deactivates the environment, and would otherwise use Spack's default (git) builtin
    repository. The file survives remove_unwanted_artifacts.
    """
    package_repo = os.path.join(tmpdir.strpath, "mock_repo")
    create_repo(package_repo)

    data = spack.util.spack_yaml.syaml_dict()
    data["mock_repo"] = package_repo
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest, extra_data={"repos": data})
    env = spack.environment.Environment(os.path.dirname(manifest))

    root = os.path.join(tmpdir.strpath, "root")
    pkgr = distribution.DistributionPackager(env, root)
    pkgr.configure_package_repos()
    pkgr.configure_spack_repos()

    pkgr.remove_unwanted_artifacts()

    scope_dir = os.path.join(pkgr.spack_dir, "etc", "spack", "defaults")
    with open(os.path.join(scope_dir, "repos.yaml")) as f:
        repos = spack.util.spack_yaml.load(f)["repos"]

    packed = os.path.join(pkgr.package_repos, os.path.basename(package_repo))
    assert repos == {"mock_repo": os.path.relpath(packed, scope_dir)}
    assert not os.path.isabs(repos["mock_repo"])
    resolved = os.path.join(scope_dir, repos["mock_repo"])
    assert os.path.realpath(resolved) == os.path.realpath(packed)
    assert os.path.isdir(resolved)


def test_DistributionPackager_configure_spack_repos_without_repos(tmpdir):
    """Without packed repositories no repos.yaml is written."""
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest)
    env = spack.environment.Environment(os.path.dirname(manifest))

    pkgr = distribution.DistributionPackager(env, os.path.join(tmpdir.strpath, "root"))
    pkgr.configure_spack_repos()

    assert not os.path.exists(
        os.path.join(pkgr.spack_dir, "etc", "spack", "defaults", "repos.yaml")
    )


def test_DistributionPackager_init_config_omits_environments_root(tmpdir, mutable_config):
    """
    Spack environments may not set config:environments_root, so `init_config` does not copy
    it from the merged configuration: the new environment can still be read.
    """
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest)
    env = spack.environment.Environment(os.path.dirname(manifest))
    pkgr = distribution.DistributionPackager(env, os.path.join(tmpdir.strpath, "root"))

    mutable_config.set("config:environments_root", os.path.join(tmpdir.strpath, "envs"))
    pkgr.init_config()

    result_config = get_manifest(pkgr.env)
    assert "environments_root" not in result_config["spack"].get("config", {})
    with pkgr.env.write_transaction():  # reading the environment raises if it sets it
        pass


def test_DistributionPackager_configure_package_settings(tmpdir):
    """
    This test verifies that `configure_package_settings` copies the contents of
    the `packages` scope from the current environment to the environment being copied.
    This test asserts that all packages are copied if `filter_externals` is `False`
    and that any packages defined as `external` are excluded from the new environment
    when `filter_externals` is `True`.
    """
    good = {"all": {"prefer": ["generator=Ninja"]}}
    bad = {"cmake": {"externals": [{"spec": "cmake@1.2.3", "prefix": "/foo/bar"}]}}

    extra_data = {"packages": {}}
    extra_data["packages"].update(good)
    extra_data["packages"].update(bad)
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest, extra_data=extra_data)
    env = spack.environment.Environment(os.path.dirname(manifest))
    root = os.path.join(tmpdir.strpath, "root")

    pkgr = distribution.DistributionPackager(env, root)

    inital_config = get_manifest(pkgr.env)
    assert "packages" not in inital_config["spack"]

    pkgr.init_config()
    result_config = get_manifest(pkgr.env)

    assert "packages" in result_config["spack"]
    assert "all" in result_config["spack"]["packages"]
    assert "prefer" in result_config["spack"]["packages"]["all"]
    assert "generator=Ninja" in result_config["spack"]["packages"]["all"]["prefer"]
    assert "cmake" in result_config["spack"]["packages"]

    pkgr.filter_exclude_configs(filter_externals=True)
    result_config = get_manifest(pkgr.env)

    assert "packages" in result_config["spack"]
    assert "all" in result_config["spack"]["packages"]
    assert "prefer" in result_config["spack"]["packages"]["all"]
    assert "generator=Ninja" in result_config["spack"]["packages"]["all"]["prefer"]
    assert "cmake" not in result_config["spack"]["packages"]

    # Make sure spack defaults are added to the packages dict
    assert good != result_config["spack"]["packages"]


def test_DistributionPackager_bundle_extra_data(tmpdir):
    """
    This test verifies that `bundle_extra_data` recursively copies the contents of the the
    `extra_data` path into the root of the distro dir being created.
    """
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest)
    env = spack.environment.Environment(os.path.dirname(manifest))

    extra_data = os.path.join(tmpdir.strpath, "data")
    os.makedirs(extra_data)
    extra_file_a = os.path.join(extra_data, "file_a.txt")
    extra_file_b = os.path.join(extra_data, "sub_dir", "file_b.txt")
    os.makedirs(os.path.dirname(extra_file_b))
    with open(extra_file_b, "w") as f:
        f.write("content")
    with open(extra_file_a, "w") as f:
        f.write("content")

    root = os.path.join(tmpdir.strpath, "root")
    expect_file_a = extra_file_a.replace(extra_data, root)
    expect_file_b = extra_file_b.replace(extra_data, root)

    pkgr = distribution.DistributionPackager(env, root, extra_data=extra_data)
    pkgr.bundle_extra_data()
    assert os.path.isfile(expect_file_a)
    assert os.path.isfile(expect_file_b)


def test_DistributionPackager_context_erases_working_dir(tmpdir):
    """
    This test verifies that `DistributionPackager` correctly configures its final state on exit.
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)

    testfile = os.path.join(root, "testfile")
    os.makedirs(root)
    with open(testfile, "w") as f:
        f.write("content")
    with env:
        assert active_environment().name == env.name
        with pkgr:
            assert active_environment() is None
            assert not os.path.exists(testfile)
        assert active_environment().name == env.name


def test_DistributionPackager_context_creates_working_dir(tmpdir):
    """
    This test verifies that `DistributionPackager` correctly configures inital state on entry.
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)

    with env:
        assert active_environment().name == env.name
        with pkgr:
            assert active_environment() is None
            assert os.path.isdir(root)
        assert active_environment().name == env.name


def test_DistributionPackager_configure_source_mirror(tmpdir, monkeypatch):
    """
    This test verifies that `configure_source_mirror` adds a relative path to the created
    mirror to the new environment.
    """

    class MockCommand:
        args = []
        call_args = []

        def __init__(self, _, cmd, args):
            self.args.append(cmd)
            self.call_args.append(args)

    pkgr, root, env = init_test_environment(tmpdir.strpath)

    monkeypatch.setattr(distribution, "call", MockCommand)
    pkgr.configure_source_mirror()
    assert MockCommand.args == ["mirror", "mirror", "mirror"]

    parser = ArgumentParser()
    test_mirror_parse.setup_parser(parser)
    with pkgr.env:
        for call in MockCommand.call_args:
            parser.parse_args(call)


def test_DistributionPackager_configure_source_mirror_filter_specs(tmpdir, monkeypatch):
    """
    This test verifies that `configure_source_mirror` adds a relative path to the created
    mirror to the new environment.
    """

    class MockCommand:
        args = []
        call_args = []

        def __init__(self, _, cmd, args):
            self.args.append(cmd)
            self.call_args.append(args)

    pkgr, root, env = init_test_environment(tmpdir.strpath)

    monkeypatch.setattr(distribution, "call", MockCommand)
    pkgr.configure_source_mirror(filter_specs=["some", "specs"])
    assert MockCommand.args == ["mirror", "mirror", "mirror"]

    parser = ArgumentParser()
    test_mirror_parse.setup_parser(parser)
    with pkgr.env:
        for call in MockCommand.call_args:
            parser.parse_args(call)


def _assert_boostrap_copy_from_env(monkeypatch, tmpdir, mirror_type):
    expect_name = "internal-source" if mirror_type == "sources" else "internal-binary"

    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")

    # Create a fake bootstrap mirror structure on disk
    fake_mirror_root = os.path.join(tmpdir.strpath, "fake_mirror")
    sources_dir = os.path.join(fake_mirror_root, "metadata")
    metadata_subdir = os.path.join(sources_dir, mirror_type)
    os.makedirs(metadata_subdir, exist_ok=True)
    with open(os.path.join(metadata_subdir, "some_data.yaml"), "w") as f:
        f.write("data")

    cache_dir = os.path.join(fake_mirror_root, "bootstrap_cache")
    os.makedirs(cache_dir, exist_ok=True)
    with open(os.path.join(cache_dir, "some_other_data.yaml"), "w") as f:
        f.write("other data")

    mock_bootstrap_config = {
        "bootstrap": {
            "sources": [
                {
                    "metadata": distribution.canonicalize_path(metadata_subdir),
                    "name": "bootstrap-mirror-name",
                }
            ]
        }
    }

    create_spack_manifest(manifest, extra_data=mock_bootstrap_config)
    env = spack.environment.Environment(os.path.dirname(manifest))

    pkgr = distribution.DistributionPackager(env, root)

    mock_data = []

    def mock_call(*args):
        mock_data.append([*args[1:]])

    monkeypatch.setattr(distribution, "call", mock_call)
    pkgr.configure_bootstrap_mirror()

    expected_bootstrap_add = [
        "bootstrap",
        [
            "add",
            "--trust",
            "--scope",
            f"env:{pkgr.env.path}",
            expect_name,
            f"../bootstrap-mirror/metadata/{mirror_type}",
        ],
    ]
    expected_update_index = ["buildcache", ["update-index", "../bootstrap-mirror/bootstrap_cache"]]

    assert expected_bootstrap_add in mock_data
    assert expected_update_index in mock_data

    assert os.path.isfile(
        os.path.join(pkgr.bootstrap_mirror, "metadata", mirror_type, "some_data.yaml")
    )
    assert os.path.isfile(
        os.path.join(pkgr.bootstrap_mirror, "bootstrap_cache", "some_other_data.yaml")
    )


def test_DistributionPackager_create_bootstrap_with_existing_sources(tmpdir, monkeypatch):
    """
    Test that _create_bootstrap identifies existing bootstrap sources in the config,
    copies the root directory of those sources, and returns the correct relative paths.
    """
    _assert_boostrap_copy_from_env(monkeypatch, tmpdir, "sources")


def test_DistributionPackager_create_bootstrap_with_existing_binaries(tmpdir, monkeypatch):
    """
    Test that _create_bootstrap identifies existing bootstrap binaries in the config,
    copies the root directory of those sources, and returns the correct relative paths.
    """
    _assert_boostrap_copy_from_env(monkeypatch, tmpdir, "binaries")


def test_DistributionPackager_configure_bootstrap_mirror_calls_update_index(tmpdir, monkeypatch):
    """
    Test that configure_bootstrap_mirror calls 'spack buildcache update-index'
    after adding the bootstrap sources.
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)

    class MockCommand:
        args = []
        call_args = []

        def __init__(self, _, cmd, args):
            self.args.append(cmd)
            self.call_args.append(args)

    monkeypatch.setattr(distribution, "call", MockCommand)

    # Mock _create_bootstrap to return a simple list
    monkeypatch.setattr(pkgr, "_create_bootstrap", lambda e: [("internal-source", "some/path")])

    pkgr.configure_bootstrap_mirror()

    assert "buildcache" in MockCommand.args

    update_index_called = False
    for cmd, args in zip(MockCommand.args, MockCommand.call_args):
        if cmd == "buildcache" and "update-index" in args:
            update_index_called = True
            assert "bootstrap_cache" in args[-1]

    assert update_index_called


def test_DistributionPackager_create_bootstrap_fallback(tmpdir, monkeypatch):
    """
    Test that if no bootstrap sources are found in config, it falls back to
    the 'bootstrap mirror' command and returns default internal-source/binary paths.
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    create_spack_manifest(manifest)
    env = spack.environment.Environment(os.path.dirname(manifest))

    def mock_call(*args):
        pass

    monkeypatch.setattr(distribution, "call", mock_call)

    pkgr = distribution.DistributionPackager(env, root)
    pkgr.bootstrap_mirror = os.path.join(root, "bootstrap-mirror")

    sources = pkgr._create_bootstrap(env)

    assert len(sources) == 2
    names = [s[0] for s in sources]
    assert "internal-source" in names
    assert "internal-binary" in names


def test_DistributionPackager_configure_bootstrap_mirror(tmpdir, monkeypatch):
    """
    This test verifies that `configure_bootstrap_mirror` does not construct a call to
    `spack bootstrap` that violates its API.
    """
    pkgr, _, _ = init_test_environment(tmpdir.strpath)

    class MockCommand:
        args = []
        call_args = []

        def __init__(self, _, cmd, args):
            self.args.append(cmd)
            self.call_args.append(args)

    monkeypatch.setattr(distribution, "call", MockCommand)
    pkgr.configure_bootstrap_mirror()

    assert MockCommand.args == ["bootstrap", "bootstrap", "bootstrap", "buildcache"]

    boostrap_parser = ArgumentParser()
    test_bootstrap_parse.setup_parser(boostrap_parser)
    buildcache_parser = ArgumentParser()
    test_buildcache_parse.setup_parser(buildcache_parser)
    parsers = {"bootstrap": boostrap_parser, "buildcache": buildcache_parser}

    with pkgr.env:
        for i, call in enumerate(MockCommand.call_args):
            parsers[MockCommand.args[i]].parse_args(call)


def test_DistributionPackager_configure_bootstrap_mirror_fallback_to_empty_env(
    tmpdir, monkeypatch
):
    """
    Test that a failure creating the bootstrap mirror falls back to using an empty environment
    (generally this has been caused by overly-restrictive compiler settings, which don't really
    apply for the bootstrap mirror).
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)

    class MockCommand:
        args = []
        call_args = []

        def __init__(self, _, cmd, args):
            self.args.append(cmd)
            self.call_args.append(args)

    monkeypatch.setattr(distribution, "call", MockCommand)
    pkgr.configure_bootstrap_mirror()

    # Verify we attempted bootstrap mirror creation and then successfully
    # configured bootstrap sources/binaries plus updated the index.
    assert MockCommand.args[0] == "bootstrap"
    assert ["update-index", "../bootstrap-mirror/bootstrap_cache"] in MockCommand.call_args
    assert "buildcache" in MockCommand.args

    bootstrap_add_calls = [
        args
        for cmd, args in zip(MockCommand.args, MockCommand.call_args)
        if cmd == "bootstrap" and args and args[0] == "add"
    ]
    assert len(bootstrap_add_calls) >= 1

    boostrap_parser = ArgumentParser()
    test_bootstrap_parse.setup_parser(boostrap_parser)
    buildcache_parser = ArgumentParser()
    test_buildcache_parse.setup_parser(buildcache_parser)
    parsers = {"bootstrap": boostrap_parser, "buildcache": buildcache_parser}

    with pkgr.env:
        for i, call in enumerate(MockCommand.call_args):
            parsers[MockCommand.args[i]].parse_args(call)


def test_DistributionPackager_configure_binary_mirror(tmpdir, monkeypatch):
    """
    This test verifies that `configure_binary_mirror` does not construct a call to
    `spack buildcache` or `spack mirror` that violates its API.
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)

    class MockCommand:
        args = []
        call_args = []

        def __init__(self, _, cmd, args):
            self.args.append(cmd)
            self.call_args.append(args)

    monkeypatch.setattr(distribution, "call", MockCommand)
    pkgr.configure_binary_mirror()

    assert len(MockCommand.call_args) == 2
    assert MockCommand.args == ["buildcache", "mirror"]

    buildcache_parser = ArgumentParser()
    test_buildcache_parse.setup_parser(buildcache_parser)
    mirror_parser = ArgumentParser()
    test_mirror_parse.setup_parser(mirror_parser)
    with pkgr.env:
        buildcache_parser.parse_args(MockCommand.call_args[0])
        mirror_parser.parse_args(MockCommand.call_args[1])


def test_DistributionPackager_get_flattened_config(tmpdir):
    """
    This test shows the parsing of the environment to package's config file
    will be fully translated to the distribution packaged environment.
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)
    flattened_config = pkgr._get_flattened_config()
    assert "definitions" in flattened_config
    assert "toolchains" in flattened_config
    for section in distribution.SKIP_CONFIG_SECTION:
        assert section not in flattened_config


def test_get_relative_paths():
    """
    Tests the functionality of creating a relative path structure for the environment's
    configuration, notably for Spack extensions.
    """
    original_paths = [
        "/home/user/project/file1.txt",
        "/home/user/project/file2.txt",
        "/home/user/project/subdir/file3.txt",
    ]
    env_path = "/home/user/project"
    dir_name = "/home/user/project/subdir"

    expected_output = ["subdir/file1.txt", "subdir/file2.txt", "subdir/file3.txt"]
    result = distribution.get_relative_paths(original_paths, env_path, dir_name)
    assert result == expected_output


def test_DistributionPackager_init_config(tmpdir, monkeypatch):
    """
    Tests the translation from the flattened config dict to the
    creation of the config file for the packaged environment.
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)
    extensions_path = os.path.join(root, "extensions")
    flattened_config = {
        "env_vars": {"set": {"SOME_ENV_VAR": "test"}},
        "config": {"extensions": ["test"]},
        "toolchains": {"toolchain": "gcc"},
        "concretizer": {},
    }
    flattened_config["config"]["extensions"] = distribution.get_relative_paths(
        extensions_path, pkgr.path, os.path.join(root, "extensions")
    )
    pkgr._create_config_file(flattened_config)
    with pkgr.env:
        for section in flattened_config:
            if section == "config":
                flattened_config[section]["extensions"] != spack.config.CONFIG.get(section)[
                    "extensions"
                ]
            elif section == "concretizer":
                assert flattened_config[section] != spack.config.CONFIG.get(section)
            else:
                assert flattened_config[section] == spack.config.CONFIG.get(section)


def test_keep_lock_option_defaults_to_false():
    """
    This test verifies that the packaged lockfile is opt-in.
    """
    subparsers = ArgumentParser().add_subparsers()
    command_dict = {}
    distribution.add_command(subparsers, command_dict)
    parser = subparsers.choices["distribution"]
    assert not parser.parse_args([]).keep_lock
    assert parser.parse_args(["--binary-only", "--keep-lock"]).keep_lock


def test_distribution_keep_lock_requires_binary_only(monkeypatch):
    """
    This test verifies that `--keep-lock` is rejected for packages that build from source.
    """
    args = MockArgs(source=True)
    args.keep_lock = True
    monkeypatch.setattr(distribution.spack.cmd, "require_active_env", lambda args: None)
    monkeypatch.setattr(distribution, "correct_mirror_args", lambda env, args: None)
    with pytest.raises(SystemExit):
        distribution.distribution(None, args)


def test_DistributionPackager_remove_unwanted_artifacts_keep_lock(tmpdir):
    """
    This test verifies that `remove_unwanted_artifacts` keeps the lockfile
    when `keep_lock` is set.
    """
    root = os.path.join(tmpdir.strpath, "root")
    manifest = os.path.join(root, "environment", "spack.yaml")
    create_spack_manifest(manifest)
    env_dir = os.path.dirname(manifest)
    env = get_fake_concretize_env(env_dir)

    pkgr = distribution.DistributionPackager(None, root, keep_lock=True)
    pkgr._env = env
    pkgr.concretize()
    pkgr.remove_unwanted_artifacts()

    assert sorted(os.listdir(env_dir)) == ["spack.lock", "spack.yaml"]


def test_DistributionPackager_bundle_lockfile(tmpdir):
    """
    This test verifies that `bundle_lockfile` copies the lockfile of the environment
    being packaged, not one from concretizing the packaged environment.
    """
    pkgr, root, env = init_test_environment(tmpdir.strpath)
    with open(env.lock_path, "w") as f:
        f.write("built specs")
    with open(pkgr.env.lock_path, "w") as f:
        f.write("re-concretized specs")

    pkgr.bundle_lockfile()
    with open(pkgr.env.lock_path) as f:
        assert f.read() == "built specs"


@pytest.mark.parametrize("keep_lock", [False, True])
def test_DistributionPackager_init_config_develop(tmpdir, keep_lock):
    """
    This test verifies that `init_config` drops the develop section only when
    `keep_lock` is set.
    """
    manifest = os.path.join(tmpdir.strpath, "base-env", "spack.yaml")
    develop = {"develop": {"foo": {"spec": "foo@=1.0", "path": "/not/on/customer/system"}}}
    create_spack_manifest(manifest, extra_data=develop)
    env = spack.environment.Environment(os.path.dirname(manifest))
    root = os.path.join(tmpdir.strpath, "root")
    pkgr = distribution.DistributionPackager(env, root, keep_lock=keep_lock)

    pkgr.init_config()
    assert ("develop" in get_manifest(pkgr.env)["spack"]) is not keep_lock
