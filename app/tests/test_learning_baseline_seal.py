"""ACC-1B-002: the manifest body is part of the independently sealed baseline."""
import json
from pathlib import Path
import pytest
from backend.review import offline_report as report
from test_learning_offline_cli import inputs


def baseline(tmp_path):
    old,ratings,cfg=inputs(tmp_path); folder=tmp_path/'baseline'
    report.freeze(old,ratings,'2026-12-31T15:59:59Z','2027-01-01',30,folder)
    return folder,cfg


@pytest.mark.parametrize('field,value',[
    ('window_days',1),('window_start','2027-01-02'),('as_of','2026-12-30T15:59:59Z'),
    ('local_day','2026-12-30'),('run_id','different-run'),('created_at','2026-11-01T00:00:00Z'),
])
def test_metadata_edit_is_rejected_before_compare_and_not_published(tmp_path,field,value):
    folder,cfg=baseline(tmp_path); path=folder/'manifest.json'
    original=report.read(path); original[field]=value; report.write(path,original)
    with pytest.raises(ValueError): report.verify_manifest(path)
    output=tmp_path/'rejected'
    with pytest.raises(ValueError): report.compare(path,cfg,output,warmup=0,repeats=1)
    assert not output.exists()
    assert list(tmp_path.glob('.rejected.attempt-*/failure.json'))


def test_missing_external_seal_is_rejected(tmp_path):
    folder,cfg=baseline(tmp_path)
    (folder/'checksums.sha256').unlink()
    with pytest.raises(ValueError): report.verify_manifest(folder/'manifest.json')
    with pytest.raises(ValueError): report.compare(folder/'manifest.json',cfg,tmp_path/'rejected',0,1)
    assert not (tmp_path/'rejected').exists()


def test_seal_covers_completed_manifest_without_cycle(tmp_path):
    folder,cfg=baseline(tmp_path)
    manifest=report.verify_manifest(folder/'manifest.json')
    assert manifest['version']==2
    entries=dict((name,h) for h,name in (line.split('  ',1) for line in (folder/'checksums.sha256').read_text().splitlines()))
    assert entries['manifest.json']==report.sha(folder/'manifest.json')
    assert 'manifest.json' not in manifest['files'] and 'checksums.sha256' not in entries
    first=report.compare(folder/'manifest.json',cfg,tmp_path/'one',0,1)
    second=report.compare(folder/'manifest.json',cfg,tmp_path/'two',0,1)
    assert first['candidate_business_hash']==second['candidate_business_hash']


def test_metadata_change_during_compare_rejected_before_publication(tmp_path,monkeypatch):
    folder,cfg=baseline(tmp_path); original=report.replay; path=folder/'manifest.json'
    def change(*args,**kwargs):
        result=original(*args,**kwargs)
        manifest=report.read(path); manifest['window_days']=1; report.write(path,manifest)
        return result
    monkeypatch.setattr(report,'replay',change)
    with pytest.raises(ValueError): report.compare(path,cfg,tmp_path/'stale',0,1)
    assert not (tmp_path/'stale').exists()
    assert list(tmp_path.glob('.stale.failed-*/failure.json'))


@pytest.mark.parametrize('field',['run_id','window_start','files','code_hashes'])
def test_resealed_manifest_still_needs_required_structure(tmp_path,field):
    folder,cfg=baseline(tmp_path); path=folder/'manifest.json'; manifest=report.read(path)
    del manifest[field]; report.write(path,manifest)
    # Deliberately recompute the external list to test schema checking independently of digest checking.
    hashes={p.relative_to(folder).as_posix():report.sha(p) for p in folder.rglob('*') if p.is_file() and p.name!='checksums.sha256'}
    (folder/'checksums.sha256').write_text(''.join(h+'  '+name+'\n' for name,h in hashes.items()))
    with pytest.raises(ValueError): report.verify_manifest(path)


def test_resealed_manifest_cannot_omit_a_required_input(tmp_path):
    folder,cfg=baseline(tmp_path); path=folder/'manifest.json'; manifest=report.read(path)
    del manifest['files']['inputs/ratings.json']; report.write(path,manifest)
    hashes={p.relative_to(folder).as_posix():report.sha(p) for p in folder.rglob('*') if p.is_file() and p.name!='checksums.sha256'}
    (folder/'checksums.sha256').write_text(''.join(h+'  '+name+'\n' for name,h in hashes.items()))
    with pytest.raises(ValueError): report.verify_manifest(path)


@pytest.mark.parametrize('include_body_seal',[False,True])
def test_old_unsealed_version_is_explicitly_rejected(tmp_path,include_body_seal):
    folder,cfg=baseline(tmp_path); path=folder/'manifest.json'; manifest=report.read(path)
    manifest['version']=1; report.write(path,manifest)
    report.seal(folder,include_manifest=include_body_seal)
    with pytest.raises(ValueError,match='v[12]'):
        report.compare(path,cfg,tmp_path/'legacy-not-published',0,1)


def test_window_change_uses_a_new_explicit_baseline(tmp_path):
    folder,cfg=baseline(tmp_path); original=(folder/'manifest.json').read_bytes()
    other=tmp_path/'one-day-baseline'
    report.freeze(tmp_path/'old.json',tmp_path/'ratings.json','2026-12-31T15:59:59Z','2027-01-01',1,other)
    first=report.compare(folder/'manifest.json',cfg,tmp_path/'thirty-days',0,1)
    second=report.compare(other/'manifest.json',cfg,tmp_path/'one-day',0,1)
    assert len(first['daily'])==30 and len(second['daily'])==1
    assert first['baseline_run_id']!=second['baseline_run_id']
    assert (folder/'manifest.json').read_bytes()==original
