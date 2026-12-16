"""Validate preserved 2026/2025 and appended 2024 source editions against exact captures."""
from pathlib import Path
from collections import Counter
import copy,gzip,html,json,re,sys,xml.etree.ElementTree as ET
from clml_projection import L,sha,local,source_paths,verify_source_partition,verify_rendered,render
from build_site import build,BASE
from validate_site import validate_html,Page
from display_rules import css_for as old_css
from display_rules_2025 import css_for as prior_css
from display_rules_2024 import css_for as new_css
R=Path(__file__).resolve().parents[1]
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def main():
    assert len(sys.argv)==3,'Pass the immutable all-year captures manifest and a fresh output report path'
    captures={int(y):Path(p).resolve() for y,p in load(Path(sys.argv[1])).items()};assert set(captures)=={2026,2025,2024};out=Path(sys.argv[2]).resolve();T=captures[2024];assert not out.exists()
    assembly=load(T/'candidate-assembly-v2.json');oldFiles=assembly['oldFiles'];allowed=set(assembly['allowedChangedOldFiles'])
    for n,p in oldFiles.items():
        assert (R/n).is_file()
        if n not in allowed:assert sha((R/n).read_bytes())==p['sha256'],'Changed historical or archived file: '+n
    catalogs={year:load(R/('releases/ukpga-'+str(year)+'-20261217/catalog.json')) for year in [2026,2025,2024]}
    combined=load(R/'catalog.json')['documents'];assert combined==catalogs[2026]['documents']+catalogs[2025]['documents']+catalogs[2024]['documents'] and len(combined)==assembly['combinedSourceBodies']
    assert len({d['id'] for d in combined})==len({d['sourceIdentifier'] for d in combined})==len({d['canonicalUrl'] for d in combined})==assembly['combinedSourceBodies']
    assert load(R/'content/documents.json')['documents']==combined
    paths=build(check=True);assert len(paths)==assembly['HTMLPages'] and len(set(paths))==assembly['HTMLPages']
    parsed={};counts=Counter();negative=Counter();sourcePuncNodes=set();bodyPaths=set()
    def reject(fn,label):
        try:fn()
        except (AssertionError,KeyError,ValueError):negative[label]+=1;return
        raise AssertionError('Actual corruption accepted: '+label)
    for year in [2026,2025,2024]:
        task=captures[year];inv=load(task/'clml-source-unit-inventory.json');review=load(task/'private-projection-review.json');intake=load(task/'structured-source-intake.json');pins=load(task/'clml-projection-pins.json')
        assert sha((R/'scripts/clml_projection.py').read_bytes())==pins['rendererSHA256']
        docs=catalogs[year]['documents'];assert len(docs)==len([d for d in review['documents'] if d['eligibilityReview']=='substantive-candidate']) and {d['id'] for d in docs}=={d['id'] for d in review['documents'] if d['eligibilityReview']=='substantive-candidate'}
        units={u['sourceIdentifier']:u for u in inv['units']};maps={}
        for a in intake['sources']:
            for kind in ['XML','HTML']:assert sha((task/a[kind]['localPath']).read_bytes())==a[kind]['sha256']
            root=ET.parse(task/a['XML']['localPath']).getroot();xp=source_paths(root);maps[a['number']]=(xp,{v:k for k,v in xp.items()});counts['sourceXMLHTMLPairs']+=1
        for index,d in enumerate(docs,1):
            xp,byPath=maps[d['actNumber']];u=units[d['sourceIdentifier']];node=byPath[d['sourceXPath']];packed=(R/d['sourceModelPath']).read_bytes();assert sha(packed)==d['modelPackedSHA256'];modelRaw=gzip.decompress(packed);assert sha(modelRaw)==d['modelUncompressedSHA256'];model=json.loads(modelRaw)
            verify_source_partition(node,xp,model);body=render(model);verify_rendered(model,body);assert sha(body)==d['bodySHA256']
            assert d['ownHeading']==u['ownHeading'] and d['sourcePnumber']==u['sourcePnumber'] and d['structuralContexts']==u['structuralContexts'] and d['sourceUnitAttributes']==u['attributes']
            path=d['path'];raw=(R/path).read_bytes();text=raw.decode('utf-8');page=validate_html(raw,path);parsed[path]=page;bodyPaths.add(path)
            assert body.encode() in raw and page.leaves==[(l['id'],l['text']) for l in model['retainedLeaves']]
            css,bindings=({2026:old_css,2025:prior_css,2024:new_css}[year])(model);assert ('<style>'+css+'</style>') in text if css else '<style>' not in text
            assert html.escape(d['ownHeading'],quote=True) in text or not d['ownHeading']
            if year==2024:
                assert d['canonicalUrl']==BASE+path.removesuffix('index.html') and ('/ukpga/'+str(year)+'/') in d['sourcePage']
                leaf=next(l for l in model['retainedLeaves'] if l['text'].strip());altered=text.replace('data-source-leaf="'+leaf['id']+'">','data-source-leaf="'+leaf['id']+'">Z',1)
                def changed_actual_leaf():
                    alteredPage=Page();alteredPage.feed(altered);assert alteredPage.leaves==[(l['id'],l['text']) for l in model['retainedLeaves']]
                reject(changed_actual_leaf,'actual-public-source-character-changed')
                bad=copy.deepcopy(model);bad['tree']['attributes']['RestrictExtent']='INVENTED'
                reject(lambda:verify_source_partition(node,xp,bad),'source-extent-invented')
                stack=[model['tree']]
                while stack:
                    n=stack.pop()
                    if n['kind']!='element':continue
                    name=local(n['qualifiedTag']);attrs=n['attributes'];selector='.source-text [data-source-node="'+sha(n['sourceXPath'])+'"].clml-Pnumber'
                    if name=='Pnumber':
                        for attribute,pseudo in [('PuncBefore','::before'),('PuncAfter','::after')]:
                            if attribute not in attrs:continue
                            rule=selector+pseudo+'{content:'+json.dumps(attrs[attribute])+'}';assert rule in text;sourcePuncNodes.add((d['id'],n['sourceXPath']))
                            wrong=text.replace(rule,selector+pseudo+'{content:"WRONG"}',1)
                            reject(lambda:assert_rule_present(wrong,rule),'actual-explicit-number-punctuation-changed')
                    if name=='OrderedList':
                        typ={'alpha':'lower-alpha','roman':'lower-roman','arabic':'decimal','alphaUpper':'upper-alpha'}[attrs['Type']];counter='n'+sha(n['sourceXPath'])[:16]
                        assert 'counter('+counter+','+typ+')' in css
                        assert 'counter-reset:'+counter+' '+str(int(attrs.get('Start','1'))-1) in css
                    stack.extend(n['children'])
            counts.update({str(year)+'BodyPages':1,'retainedSourceLeaves':len(model['retainedLeaves']),'sourceOmissions':len(model['omissions'])})
            if index%300==0:print({'year':year,'validatedBodyPages':index},flush=True)
        for a in inv['acts']:
            path=('acts/'+(str(year)+'/' if year!=2026 else '')+str(a['number'])+'/index.html');text=(R/path).read_text(encoding='utf-8');byPath=maps[a['number']][1]
            for h in a['unassignedPrimaryTextForActOverviewNotDiscarded']:
                node=byPath[h['sourceXPath']];assert sha(ET.tostring(node,encoding='utf-8'))==h['sourceSubtreeSHA256'] and html.escape(h['text'],quote=True) in text
    assert len(sourcePuncNodes)==len(load(T/'retained-vocabulary-review.json')['explicitSourceNumberPunctuationToApplyInDisplayCSS'])
    for path in paths:
        if path not in parsed:parsed[path]=validate_html((R/path).read_bytes(),path)
    ns='{http://www.sitemaps.org/schemas/sitemap/0.9}';urls=[n.text for n in ET.parse(R/'sitemap.xml').findall(ns+'url/'+ns+'loc')];assert set(urls)=={BASE+p.removesuffix('index.html') for p in paths} and len(urls)==len(paths)
    newReleaseMap=ET.parse(R/'releases/ukpga-2024-20261217/sitemap.xml');releaseURLs=[n.text for n in newReleaseMap.findall(ns+'url/'+ns+'loc')];assert len(releaseURLs)==assembly['newReleaseSitemapURLs'] and set(releaseURLs)<set(urls)
    assert all(d['canonicalUrl'] in releaseURLs for d in catalogs[2024]['documents'])
    held=load(T/'wording-context-inventory.json')['emptyOrMediaOnlyHolds']
    assert not any(d['id'] in path for path in paths for d in held)
    files=[f for f in R.rglob('*') if f.is_file() and '.git' not in f.parts and '__pycache__' not in f.parts];size=sum(f.stat().st_size for f in files);largest=max(f.stat().st_size for f in files);assert size<700000000 and largest<95000000
    result={'passed':True,'sourceXMLHTMLPairs':counts['sourceXMLHTMLPairs'],'bodyCounts':dict(counts),'allHTML':len(paths),'canonicalAndPublisherAndNoScriptAndLocalPrivacyAndBannerChecks':True,'allLocalLinksExist':True,'old2868BodiesAndAllArchivedFilesPreserved':True,'allSourceModelsAndActualBodiesReplayed':True,'allOutsideUnitSourceHeadingsReplayed':True,'sourceNumberPunctuationNodes':len(sourcePuncNodes),'actualCorruptionsRejected':dict(negative),'deterministicBuild':True,'sourceSpecificPinnedRenderersPreserved':True,'totalCandidateBytes':size,'largestFileBytes':largest,'newReleaseSitemapURLs':len(releaseURLs),'publicDeploymentClaimed':False}
    out.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8',newline='\n');print(result,flush=True)
def assert_rule_present(text,rule):assert rule in text
if __name__=='__main__':main()
