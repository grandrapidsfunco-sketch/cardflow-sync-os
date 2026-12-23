import pathlib
s=pathlib.Path(__file__).parent.parent.joinpath("sync_os.py").read_text()
assert 'Catalog data (from CardFlow)</h3><button' in s
assert 'Refresh now' in s and '/api/catalog/refresh' in s
assert 'catalog_stats(force=True)' in s
# V0.5.21: force waits synchronously, honest status
assert '"force":bool(force)}' in s and 'timeout=120 if force' in s
assert 'Refresh did not finish' in s and 'j.ok' in s
assert '0.5.22 Alpha' in s
print("catalog-refresh PASS")
