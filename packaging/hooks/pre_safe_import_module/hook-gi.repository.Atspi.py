"""Tell modulegraph that GI creates the AT-SPI binding dynamically."""


def pre_safe_import_module(api):
    api.add_runtime_module(api.module_name)
