"""Replay retained CLML source, actual HTML, headings, links and integration guards."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit,unquote
from collections import Counter
import copy,gzip,hashlib,json,re,sys,xml.etree.ElementTree as ET
from clml_projection import L,sha,source_paths,verify_source_partition,verify_rendered,render
from build_site import build,BASE
from display_rules import css_for
R=Path(__file__).resolve().parents[1]
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}
class Page(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.links=[];self.canonical=[];self.noscript=False;self.inNo=False;self.leaves=[];self.active=None;self.text=[];self.stack=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag not in VOID:self.stack.append(tag)
        if tag=='noscript':self.inNo=True
        if tag=='iframe' and self.inNo and a.get('src')=='https://www.googletagmanager.com/ns.html?id=GTM-NV2WWQXB':self.noscript=True
        if tag=='link' and a.get('rel')=='canonical':self.canonical.append(a['href'])
        if tag in ['a','link'] and a.get('href'):self.links.append(a['href'])
        if tag=='script' and a.get('src'):self.links.append(a['src'])
        if 'data-source-leaf' in a:assert self.active is None;self.active=(a['data-source-leaf'],len(self.stack));self.text=[]
    def handle_endtag(self,tag):
        if tag in VOID:return
        assert self.stack and self.stack[-1]==tag,('Mismatched HTML nesting',tag,self.stack[-3:])
        if self.active and self.active[1]==len(self.stack):self.leaves.append((self.active[0],''.join(self.text)));self.active=None
        self.stack.pop()
        if tag=='noscript':self.inNo=False
    def handle_data(self,s):
        if self.active:self.text.append(s)
def validate_html(raw,path):
    text=raw.decode('utf-8');p=Page();p.feed(text);p.close();assert not p.stack
    assert p.canonical==[BASE+path.removesuffix('index.html')] and p.noscript
    for required in ['G-2ZYSF0173P','GTM-NV2WWQXB','9f3423bb0d034d91bbe1a12afeff2429','ca-pub-9767176956440077','https://nanalab.kr/src_cdn/banner/astra.js','data-nana-local-guard','data-nana-url-privacy','http-equiv="Content-Security-Policy"']:
        assert required in text,required
    assert text.index('data-nana-local-guard')<text.index('https://nanalab.kr/src_cdn/banner/astra.js')
    assert 'noindex' not in text.lower()
    for href in p.links:
        u=urlsplit(href)
        if u.scheme or href.startswith('//') or href.startswith('#'):continue
        target=(R/path).parent/unquote(u.path)
        if not u.path:continue
        target=target.resolve();assert target.is_relative_to(R.resolve())
        if href.endswith('/'):target=target/'index.html'
        assert target.is_file(),('Missing local link',path,href)
    return p
def main():
    assert len(sys.argv)==2,'Provide the immutable original-capture task directory'
    T=Path(sys.argv[1]).resolve();inv=load(T/'clml-source-unit-inventory.json');review=load(T/'private-projection-review.json');intake=load(T/'structured-source-intake.json')
    pins=load(R/'clml-projection-pins.json');assert sha((R/'scripts/clml_projection.py').read_bytes())==pins['rendererSHA256']
    roots={};pathMaps={};corruptions=Counter();counts=Counter();candidate=load(R/'catalog.json');assert len(candidate['documents'])==1491
    assert len({d['sourceIdentifier'] for d in candidate['documents']})==1491
    assert {d['id'] for d in candidate['documents']}=={d['id'] for d in review['documents'] if d['eligibilityReview']=='substantive-candidate'}
    units={u['sourceIdentifier']:u for u in inv['units']}
    for a in intake['sources']:
        for format in ['XML','HTML']:assert sha((T/a[format]['localPath']).read_bytes())==a[format]['sha256']
        root=ET.fromstring((T/a['XML']['localPath']).read_bytes());roots[a['number']]=root;pathMaps[a['number']]=(source_paths(root),{v:k for k,v in source_paths(root).items()})
    def reject(fn,label):
        try:fn()
        except (AssertionError,KeyError,ValueError):corruptions[label]+=1;return
        raise AssertionError('Accepted corruption: '+label)
    paths=build(check=True)
    for n,d in enumerate(candidate['documents'],1):
        u=units[d['sourceIdentifier']];maps,byPath=pathMaps[d['actNumber']];node=byPath[d['sourceXPath']]
        packed=(R/d['sourceModelPath']).read_bytes();assert sha(packed)==d['modelPackedSHA256'];m=json.loads(gzip.decompress(packed))
        verify_source_partition(node,maps,m);body=render(m);verify_rendered(m,body);assert sha(body)==d['bodySHA256']
        assert d['ownHeading']==u['ownHeading'] and d['sourcePnumber']==u['sourcePnumber'] and d['structuralContexts']==u['structuralContexts'] and d['sourceUnitAttributes']==u['attributes']
        raw=(R/d['path']).read_bytes();parsed=validate_html(raw,d['path'])
        css,bindings=css_for(m)
        assert ('<style>'+css+'</style>') in raw.decode() if css else '<style>' not in raw.decode()
        assert body.encode() in raw and parsed.leaves==[(x['id'],x['text']) for x in m['retainedLeaves']]
        assert html_text(d['ownHeading']) in raw.decode() or not d['ownHeading']
        leaf=next(x for x in m['retainedLeaves'] if x['text'].strip())
        altered=raw.decode().replace('data-source-leaf="'+leaf['id']+'">','data-source-leaf="'+leaf['id']+'">X',1)
        def check_actual():
            actual=Page();actual.feed(altered);assert actual.leaves==[(x['id'],x['text']) for x in m['retainedLeaves']]
        reject(check_actual,'changed-actual-public-source-leaf')
        corrupted=copy.deepcopy(m);corrupted['tree']['attributes']['RestrictExtent']='invented'
        reject(lambda:verify_source_partition(node,maps,corrupted),'invented-source-extent')
        counts.update(documents=1,retainedLeaves=len(m['retainedLeaves']),omissions=len(m['omissions']))
        if n%250==0:print({'validatedBodies':n},flush=True)
    details={d['path'] for d in candidate['documents']}
    for path in paths:
        if path not in details:validate_html((R/path).read_bytes(),path)
    for entry in load(R/'act-structural-headings.json'):
        byPath=pathMaps[entry['actNumber']][1];page=(R/'acts'/str(entry['actNumber'])/'index.html').read_text(encoding='utf-8')
        for h in entry['headings']:
            node=byPath[h['sourceXPath']];assert sha(ET.tostring(node,encoding='utf-8'))==h['sourceSubtreeSHA256'];assert html_text(h['text']) in page
    sm=ET.parse(R/'sitemap.xml');urls=[n.text for n in sm.findall('.//{*}loc')];assert set(urls)=={BASE+p.removesuffix('index.html') for p in paths} and len(urls)==len(paths)
    files=[f for f in R.rglob('*') if f.is_file() and '__pycache__' not in f.parts];size=sum(f.stat().st_size for f in files);largest=max(f.stat().st_size for f in files);assert size<700000000 and largest<95000000
    result={'passed':True,'sourceXMLHTMLHashPairs':len(roots),'counts':dict(counts),'HTMLPages':len(paths),'allHTMLFourPublisherAndNoscriptAndLocalPrivacyGuards':True,'allLocalLinksAndCanonicalsAndSitemap':True,'allActualBodyLeavesAndSourceAttributesReplayed':True,'allOutsideUnitStructuralHeadingsReplayed':True,'corruptionsRejected':dict(corruptions),'deterministicBuild':True,'bytes':size,'largestFileBytes':largest,'published':False,'officialNormativeStreamDiagnosticRemainsSeparate':True}
    result['sourceAttributeDisplayCSSReplayed']=True
    result['validatorSHA256']=sha(Path(__file__).read_bytes())
    out=T/'candidate-native-validation-with-display.json';assert not out.exists();out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(result,flush=True)
def html_text(s):
    import html
    return html.escape(s,quote=True)
if __name__=='__main__':main()
