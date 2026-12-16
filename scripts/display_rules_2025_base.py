"""Display only source-declared CLML list and quotation attributes."""
import json
from clml_projection import local,sha

def css_for(model):
    rules=[]; inventory=[]
    def walk(n):
        if n['kind']!='element':return
        name=local(n['qualifiedTag']); a=n['attributes']; selector='[data-source-node="'+sha(n['sourceXPath'])+'"]'
        if name=='OrderedList':
            assert set(a)<= {'Type','Decoration','Start'},a
            typ={'alpha':'lower-alpha','roman':'lower-roman','arabic':'decimal','alphaUpper':'upper-alpha'}[a['Type']]
            decoration=a.get('Decoration','none'); assert decoration in ['parens','period','none']
            counter='n'+sha(n['sourceXPath'])[:16]; start=int(a.get('Start','1'))-1
            content={'parens':'"(" counter('+counter+','+typ+') ")"','period':'counter('+counter+','+typ+') "."','none':'counter('+counter+','+typ+')'}[decoration]
            rules.extend([selector+'{counter-reset:'+counter+' '+str(start)+'}',selector+'>.clml-ListItem{counter-increment:'+counter+'}',selector+'>.clml-ListItem:before{content:'+content+'}'])
            inventory.append({'sourceXPath':n['sourceXPath'],'kind':name,'attributes':a,'cssCounter':counter})
        if name=='UnorderedList':assert a.get('Decoration')=='none'
        if name=='BlockAmendment':
            fmt=a.get('Format'); assert fmt in ['double','single','none','default'],fmt
            if fmt in ['double','single']:
                left,right=('“','”') if fmt=='double' else ('‘','’')
                rules.extend([selector+':before{content:'+json.dumps(left)+'}',selector+':after{content:'+json.dumps(right)+'}'])
            inventory.append({'sourceXPath':n['sourceXPath'],'kind':name,'attributes':a,'display':'source-declared quotation format; default uses block indentation only'})
        for c in n['children']:walk(c)
    walk(model['tree']); return '\n'.join(rules),inventory
