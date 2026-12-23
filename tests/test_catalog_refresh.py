import pathlib
s=pathlib.Path(__file__).parent.parent.joinpath("sync_os.py").read_text()
assert 'Catalog data (from CardFlow)</h3><button' in s
assert 'Refresh now' in s and '/api/catalog/refresh' in s
assert 'catalog_stats(force=True)' in s and '"force":bool(force)' in s
assert '0.5.20 Alpha' in s
print("catalog-refresh PASS")
