"""Preserve old display rules and apply explicit 2025 source number punctuation."""
import json
from clml_projection import local,sha
from display_rules_2025_base import css_for as original_css_for
def css_for(model):
    original,bindings=original_css_for(model);rules=[original] if original else []
    def walk(n):
        if n['kind']!='element':return
        if local(n['qualifiedTag'])=='Pnumber':
            a=n['attributes'];selector='.source-text [data-source-node="'+sha(n['sourceXPath'])+'"].clml-Pnumber'
            for attribute,pseudo in [('PuncBefore','::before'),('PuncAfter','::after')]:
                if attribute in a:
                    assert a[attribute] in ['', '.', '(', ')']
                    rules.append(selector+pseudo+'{content:'+json.dumps(a[attribute])+'}')
                    bindings.append({'sourceXPath':n['sourceXPath'],'kind':'explicit-number-punctuation','attribute':attribute,'value':a[attribute]})
        for c in n['children']:walk(c)
    walk(model['tree']);return '\n'.join(rules),bindings
