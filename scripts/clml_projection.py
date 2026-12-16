"""Lossless retained-leaf CLML projection; official-HTML admission is a separate gate."""
from collections import Counter
import hashlib,html,json,re,xml.etree.ElementTree as ET
from urllib.parse import urlsplit

VERSION='clml-retained-leaf-uk-2026-v1'
L='{http://www.legislation.gov.uk/namespaces/legislation}'
MEDIA={'Tabular':'table','Formula':'formula','Figure':'figure','Image':'image'}
EDITORIAL={'CommentaryRef':'editorial-commentary-reference'}
INLINE={'Text','Span','Term','Emphasis','Strong','SmallCaps','Uppercase','Inferior','Superior','Substitution','Addition','Repeal','InlineAmendment','Citation','CitationSubRef','InternalLink','ExternalLink','Pnumber','Number','DateText','AppendText','Character','Abbreviation','Acronym'}

def sha(value):
    return hashlib.sha256(value if isinstance(value,bytes) else value.encode('utf-8')).hexdigest()

def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def local(tag):return tag.rsplit('}',1)[-1]

def source_paths(root):
    out={root:'/'+local(root.tag)+'[1]'};used=set(out.values())
    def walk(node):
        seen=Counter()
        for child in node:
            seen[child.tag]+=1
            path=out[node]+'/'+local(child.tag)+'['+str(seen[child.tag])+']'
            assert path not in used,'Ambiguous qualified-name source path'
            used.add(path);out[child]=path;walk(child)
    walk(root);return out

def omission_reason(node):
    if node.tag.startswith(L):return MEDIA.get(local(node.tag)) or EDITORIAL.get(local(node.tag))
    if node.tag.startswith('{http://www.w3.org/1998/Math/MathML}'):
        return 'mathematical-markup'
    return None

def project_unit(node,paths,allowed_retained_qnames):
    leaves=[];omissions=[];counts=Counter()
    def leaf(owner,slot,value):
        record={'sourceXPath':paths[owner],'slot':slot,'text':value,'sha256':sha(value)}
        record['id']=sha(canonical(record));leaves.append(record)
        return {'kind':'text',**record}
    def walk(current):
        why=omission_reason(current)
        if why:
            record={'kind':'omission','sourceXPath':paths[current],'qualifiedTag':current.tag,'sourceSubtreeXMLSHA256':sha(ET.tostring(current,encoding='utf-8')),'sourceAttributesSHA256':sha(canonical(dict(current.attrib))),'reason':why}
            omissions.append(record);return record
        assert current.tag in allowed_retained_qnames,('Unreviewed retained QName',current.tag,paths[current])
        counts[current.tag]+=1
        children=[]
        if current.text is not None:children.append(leaf(current,'text',current.text))
        for child in current:
            children.append(walk(child))
            if child.tail is not None:children.append(leaf(child,'tail',child.tail))
        return {'kind':'element','sourceXPath':paths[current],'qualifiedTag':current.tag,'attributes':dict(current.attrib),'children':children}
    tree=walk(node);text=''.join(x['text'] for x in leaves)
    result={'renderer':VERSION,'sourceRootXPath':paths[node],'sourceRootQualifiedTag':node.tag,'sourceSubtreeXMLSHA256':sha(ET.tostring(node,encoding='utf-8')),'tree':tree,'retainedLeaves':leaves,'omissions':omissions,'retainedQNameCounts':dict(counts),'retainedTextSHA256':sha(text),'retainedTextCharacters':len(text),'retainedNonWhitespaceCharacters':len(re.sub(r'\s+','',text))}
    verify_source_partition(node,paths,result)
    return result

def verify_source_partition(node,paths,projection):
    """An independent source walk accounts for every nonempty source text/tail slot."""
    assert projection['sourceRootXPath']==paths[node] and projection['sourceSubtreeXMLSHA256']==sha(ET.tostring(node,encoding='utf-8'))
    expected=[];omitted=[];expectedNodes={};expectedCounts=Counter()
    def walk(n):
        why=omission_reason(n)
        if why:
            omitted.append((paths[n],n.tag,sha(ET.tostring(n,encoding='utf-8')),sha(canonical(dict(n.attrib))),why));return
        signature=[];expectedCounts[n.tag]+=1
        if n.text is not None:expected.append((paths[n],'text',n.text,sha(n.text)));signature.append(('text',paths[n],'text'))
        for child in n:
            signature.append(('omission' if omission_reason(child) else 'element',paths[child]))
            walk(child)
            if child.tail is not None:expected.append((paths[child],'tail',child.tail,sha(child.tail)));signature.append(('text',paths[child],'tail'))
        expectedNodes[paths[n]]=(n.tag,dict(n.attrib),signature)
    walk(node)
    actual=[(x['sourceXPath'],x['slot'],x['text'],x['sha256']) for x in projection['retainedLeaves']]
    assert actual==expected,'Missing,changed,reordered or invented retained source leaves'
    actualOmitted=[(x['sourceXPath'],x['qualifiedTag'],x['sourceSubtreeXMLSHA256'],x['sourceAttributesSHA256'],x['reason']) for x in projection['omissions']]
    assert actualOmitted==omitted,'Missing,changed,reordered or invented source omissions'
    observedLeaves=[];observedOmissions=[];observedNodes=[]
    def model(n):
        if n['kind']=='text':
            assert n['id']==sha(canonical({k:n[k] for k in ['sourceXPath','slot','text','sha256']}))
            observedLeaves.append((n['sourceXPath'],n['slot'],n['text'],n['sha256']));return
        if n['kind']=='omission':observedOmissions.append((n['sourceXPath'],n['qualifiedTag'],n['sourceSubtreeXMLSHA256'],n['sourceAttributesSHA256'],n['reason']));return
        assert n['kind']=='element'
        signature=[(c['kind'],c['sourceXPath'],c['slot']) if c['kind']=='text' else (c['kind'],c['sourceXPath']) for c in n['children']]
        assert (n['qualifiedTag'],n['attributes'],signature)==expectedNodes[n['sourceXPath']],'Source structure or attributes changed'
        observedNodes.append(n['sourceXPath'])
        for child in n['children']:model(child)
    model(projection['tree']);assert observedLeaves==expected and observedOmissions==omitted
    assert len(observedNodes)==len(set(observedNodes))==len(expectedNodes) and set(observedNodes)==set(expectedNodes)
    assert dict(expectedCounts)==projection['retainedQNameCounts'] and projection['sourceRootQualifiedTag']==node.tag
    text=''.join(x[2] for x in expected)
    assert projection['retainedTextSHA256']==sha(text) and projection['retainedTextCharacters']==len(text) and projection['retainedNonWhitespaceCharacters']==len(re.sub(r'\s+','',text))
    assert all(set(x)=={'kind','sourceXPath','qualifiedTag','sourceSubtreeXMLSHA256','sourceAttributesSHA256','reason'} for x in projection['omissions']),'Excluded source payload must not leak into public omission metadata'

def render(projection):
    def walk(n):
        if n['kind']=='text':return '<span data-source-leaf="'+n['id']+'">'+html.escape(n['text'],quote=False)+'</span>'
        if n['kind']=='omission':
            label='Editorial note omitted.' if n['reason']=='editorial-commentary-reference' else n['reason'].replace('-',' ').capitalize()+' omitted.'
            return '<span class="source-omission" data-source-omission="'+sha(canonical(n))+'" data-omission-kind="'+n['reason']+'">['+label+']</span>'
        name=local(n['qualifiedTag']);assert re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]*',name)
        tag='span' if name in INLINE else 'div';attrs=n['attributes']
        attr=' class="clml-'+name+'" data-source-node="'+sha(n['sourceXPath'])+'"'
        sourceid=attrs.get('id')
        if sourceid:attr+=' id="src-'+html.escape(sourceid,quote=True)+'"'
        uri=attrs.get('URI') or attrs.get('DocumentURI') if name in ['ExternalLink','InternalLink','Citation','CitationSubRef'] else None
        if uri and urlsplit(uri).scheme in ['http','https']:
            tag='a';attr+=' href="'+html.escape(uri,quote=True)+'" rel="noopener noreferrer"'
        if name=='Strong':tag='strong'
        elif name=='Emphasis':tag='em'
        elif name in ['Superior','Superscript']:tag='sup'
        elif name in ['Inferior','Subscript']:tag='sub'
        return '<'+tag+attr+'>'+''.join(walk(c) for c in n['children'])+'</'+tag+'>'
    return '<div class="source-text" data-clml-renderer="'+VERSION+'">'+walk(projection['tree'])+'</div>'

def verify_rendered(projection,body):
    from html.parser import HTMLParser
    class Read(HTMLParser):
        def __init__(self):super().__init__(convert_charrefs=True);self.depth=0;self.active=None;self.buff=[];self.leaves=[];self.omissions=[]
        def handle_starttag(self,tag,attrs):
            a=dict(attrs);self.depth+=1
            if 'data-source-leaf' in a:assert self.active is None;self.active=(a['data-source-leaf'],self.depth);self.buff=[]
            if 'data-source-omission' in a:self.omissions.append(a['data-source-omission'])
        def handle_endtag(self,tag):
            if self.active and self.active[1]==self.depth:self.leaves.append((self.active[0],''.join(self.buff)));self.active=None;self.buff=[]
            self.depth-=1
        def handle_data(self,s):
            if self.active:self.buff.append(s)
    r=Read();r.feed(body);r.close();assert r.depth==0 and r.active is None
    assert r.leaves==[(x['id'],x['text']) for x in projection['retainedLeaves']],'Rendered source leaf bytes differ'
    assert r.omissions==[sha(canonical(x)) for x in projection['omissions']],'Rendered omission positions or markers differ'
    assert body==render(projection),'Rendered source structure differs from the pinned model'
