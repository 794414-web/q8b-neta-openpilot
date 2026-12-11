#!/usr/bin/env python3
"""CI validation for the published archives; no project imports or hardware access."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.parse
import urllib.request

root=Path(__file__).resolve().parents[1]
repo=os.environ.get('GITHUB_REPOSITORY','794414-web/q8b-neta-openpilot')
tag='q8b-snapshot-20261211'
token=os.environ.get('GITHUB_TOKEN')
headers={'User-Agent':'q8b-bundle-integrity','Accept':'application/vnd.github+json'}
if token:
    headers['Authorization']='Bearer '+token
class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,url):
        redirected=super().redirect_request(req,fp,code,msg,headers,url)
        if redirected and urllib.parse.urlparse(req.full_url).hostname!=urllib.parse.urlparse(url).hostname:
            redirected.remove_header('Authorization')
        return redirected
opener=urllib.request.build_opener(SafeRedirect())
with opener.open(urllib.request.Request('https://api.github.com/repos/'+repo+'/releases/tags/'+tag,headers=headers),timeout=60) as response:
    release=json.load(response)
assets={x['name']:x for x in release['assets']}
manifest=json.loads((root/'release_support/files.json').read_text())
expected=json.loads((root/'release_support/assets.json').read_text())
results=[]
def run(args,cwd=root,expect_success=True):
    p=subprocess.run([sys.executable,*args],cwd=cwd,capture_output=True,text=True)
    print(p.stdout[-6000:])
    if p.stderr: print(p.stderr[-2000:])
    assert (p.returncode==0)==expect_success,(args,p.returncode)
    return p

def download(name,folder):
    dest=folder/name
    asset=assets[name]
    h=hashlib.sha256()
    size=0
    req=urllib.request.Request(asset['url'],headers={**headers,'Accept':'application/octet-stream'})
    with opener.open(req,timeout=120) as response,dest.open('wb') as out:
        while chunk:=response.read(4*1024*1024):
            out.write(chunk);h.update(chunk);size+=len(chunk)
    assert size==asset['size'],(name,size,asset['size'])
    assert asset.get('digest')=='sha256:'+h.hexdigest(),(name,'GitHub asset digest mismatch')
    results.append({'name':name,'size':size,'sha256':h.hexdigest()})
    return dest

run(['release_support/verify.py','--source-only'])
with tempfile.TemporaryDirectory(prefix='q8b-ci-') as tmp:
    tmp=Path(tmp)
    runtime=download(expected['name'],tmp)
    assert results[-1]['sha256']==expected['sha256']
    run(['release_support/fetch_assets.py','--archive',str(runtime)])
    run(['release_support/verify.py'])
    full=download('q8b-openpilot-20261211-aarch64.tar.gz',tmp)
    extracted=tmp/'complete'
    extracted.mkdir()
    recorded_links={e['path']:e['target'] for e in manifest['files'] if e['type']=='symlink'}
    def checked_data_filter(member,destination):
        safe=tarfile.data_filter(member,destination)
        if safe is not None and member.issym():
            # Recent Python normalizes trailing slashes in link text. Preserve
            # the recorded bytes only after both safety and target checks.
            assert recorded_links.get(member.name)==member.linkname,member.name
            original_target=(Path(destination)/member.name).parent/member.linkname
            assert original_target.resolve().is_relative_to(Path(destination).resolve()),member.name
            safe=safe.replace(linkname=member.linkname)
        return safe
    with tarfile.open(full,'r:gz') as tar:
        tar.extractall(extracted,filter=checked_data_filter)
    run([str(extracted/'release_support/verify.py'),'--root',str(extracted)],extracted)
    # A byte changed after download must fail before any replacement is allowed.
    with runtime.open('r+b') as stream:
        first=stream.read(1)
        stream.seek(0)
        stream.write(bytes([first[0]^1]))
    run(['release_support/fetch_assets.py','--archive',str(runtime)],expect_success=False)
result={'passed':True,'scope':'Linux checkout links/modes, source hashes, asset installation, full archive verification and corrupted-download rejection; no runtime startup','archives':results,'manifest_files':len(manifest['files'])}
print('BUNDLE_VALIDATION '+json.dumps(result))
Path(os.environ.get('RUNNER_TEMP',str(root)),'q8b-bundle-validation.json').write_text(json.dumps(result,indent=2))
