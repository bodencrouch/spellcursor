"""Collect the explicit AT-SPI 2.0 dependency and its GI dependencies."""
from PyInstaller.utils.hooks.gi import GiModuleInfo


def hook(hook_api):
    module = GiModuleInfo('Atspi', '2.0')
    if not module.available:
        raise RuntimeError('AT-SPI 2.0 typelib unavailable in the build environment')
    binaries, datas, hiddenimports = module.collect_typelib_data()
    hook_api.add_binaries(binaries)
    hook_api.add_datas(datas)
    hook_api.add_imports(*hiddenimports)
