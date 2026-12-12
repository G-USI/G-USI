python_sources()

python_tests(
    name="tests",
)

pex_binary(
    name="bin",
    entry_point="api.py",
)

openapi_from_pex(
    name="openapi",
    entry_point="api.py:export_openapi",
    dependencies=[":bin"],
)
