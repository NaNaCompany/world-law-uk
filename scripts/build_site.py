"""Build static routes from retained content inputs and shared publisher templates."""
from pathlib import Path
import gzip,html,json
R=Path(__file__).resolve().parents[1];BASE='https://nanalab.kr/world-law-uk/'
def build(check=False):
    inputs=json.loads(gzip.decompress((R/'data/route-inputs.json.gz').read_bytes()))
    prefix=(R/'templates/page-prefix.tpl').read_text(encoding='utf-8');suffix=(R/'templates/page-suffix.tpl').read_text(encoding='utf-8')
    paths=[]
    for route in inputs:
        path=route['path'];target=R/path;assert target.resolve().is_relative_to(R.resolve())
        depth=len(Path(path).parts)-1
        head=prefix.replace('__LANG__',route['lang']).replace('__TITLE__',html.escape(route['title'],quote=True)).replace('__CANONICAL__',BASE+path.removesuffix('index.html')).replace('__STYLE__','../'*depth+'style.css')
        raw=(head.replace('</head>',route['extra']+'</head>')+'<main>'+route['content']+'</main>'+suffix).encode()
        if check:assert target.read_bytes()==raw,'Non-deterministic or unbuilt route: '+path
        else:target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        paths.append(path)
    assert len(paths)==len(set(paths))
    return paths
if __name__=='__main__':
    import sys
    print({'routes':len(build('--check' in sys.argv)),'checkOnly':'--check' in sys.argv})
