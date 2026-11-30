"""Safe local renderer for a documented Mermaid flowchart/sequence subset.

No JavaScript or remote service. Other Mermaid grammar remains editable source but
is NOT claimed renderable. Text is XML escaped and nodes are bounded.
"""
from __future__ import annotations
import html
import re


def _clean(s:str)->str:
    return re.sub(r'[\x00-\x1f]', ' ',s).strip()[:130]


def diagram_svg(source:str)->bytes:
    source=re.sub(r'^```(?:mermaid)?\s*|\s*```$', '',source.strip(), flags=re.I)
    lines=[l.strip() for l in source.splitlines() if l.strip() and not l.strip().startswith('%%')][:70]
    if not lines: raise ValueError('No diagram source. Enter Mermaid flowchart TD or sequenceDiagram syntax.')
    if lines[0].lower().startswith('sequencediagram'):
        return _sequence(lines[1:]).encode()
    if not re.match(r'^(?:flowchart|graph)\s+(?:TD|TB|LR)\b',lines[0],re.I):
        raise ValueError('Supported diagram subset: flowchart TD/TB/LR or sequenceDiagram')
    return _flowchart(lines[1:]).encode()


def _flowchart(lines:list[str])->str:
    nodes:dict[str,str]={}
    edges=[]
    node_re=r'([\w-]{1,38})(?:\[\"?([^\]]{1,130})\"?\]|\(\"?([^)]{1,130})\"?\))?'
    for line in lines:
        match=re.search(node_re+r'\s*(-->|---|-.->|==>)\s*'+node_re,line)
        if match:
            a,label1,label2,edge,b,label3,label4=match.groups()
            nodes[a]=_clean(label1 or label2 or nodes.get(a,a)).strip('"')
            nodes[b]=_clean(label3 or label4 or nodes.get(b,b)).strip('"')
            edges.append((a,b))
        else:
            single=re.match(node_re+r'$',line)
            if single:
                key,label1,label2=single.groups()
                nodes[key]=_clean(label1 or label2 or key).strip('"')
    if not nodes:raise ValueError('No renderable nodes found. Use A[Start] --> B[Finish].')
    if len(nodes)>35:raise ValueError('Diagram exceeds 35 nodes')
    ids=list(nodes)
    # Deterministic directed levels; cycles safely limited to 10 iterations.
    level={key:0 for key in ids}
    for _ in range(min(len(nodes),10)):
        changed=False
        for a,b in edges:
            if a!=b and level[b]<min(level[a]+1,8):level[b]=min(level[a]+1,8);changed=True
        if not changed:break
    bylevel={n:[k for k in ids if level[k]==n] for n in sorted(set(level.values()))}
    pos={}
    for row,(depth,ids_on_level) in enumerate(bylevel.items()):
        for col,key in enumerate(ids_on_level):pos[key]=(44+col*258,50+row*138)
    width=max(560,max((x+260 for x,y in pos.values()),default=560))
    height=max(210,max((y+130 for x,y in pos.values()),default=210))
    out=[_svg_begin(width,height)]
    for a,b in edges:
        if a not in pos or b not in pos:continue
        x1,y1=pos[a];x2,y2=pos[b]
        if y1==y2:out.append(f'<path d="M{x1+210} {y1+37} L{x2} {y2+37}" stroke="#8174c6" stroke-width="2" marker-end="url(#arrow)" fill="none"/>')
        else:out.append(f'<path d="M{x1+105} {y1+73} C{x1+105} {y1+105},{x2+105} {y2-27},{x2+105} {y2}" stroke="#8174c6" stroke-width="2" marker-end="url(#arrow)" fill="none"/>')
    for key,(x,y) in pos.items():
        label=html.escape(nodes[key])
        out.extend([f'<rect x="{x}" y="{y}" width="210" height="75" rx="13" fill="#fff" stroke="#cfcaf0" stroke-width="1.4"/>',
                    f'<rect x="{x}" y="{y}" width="6" height="75" rx="3" fill="#7a67df"/>',
                    f'<text x="{x+105}" y="{y+40}" text-anchor="middle" font-family="Arial,sans-serif" font-size="12" fill="#2e3556">{label[:46]}</text>'])
    return ''.join(out)+'</svg>'


def _sequence(lines:list[str])->str:
    people=[];messages=[]
    for line in lines:
        m=re.match(r'participant\s+([\w-]+)(?:\s+as\s+(.+))?',line,re.I)
        if m:
            people.append((m.group(1),_clean(m.group(2) or m.group(1))))
            continue
        m=re.match(r'([\w-]+?)\s*(-->>|->>|-->|->)\s*([\w-]+)\s*:\s*(.+)',line)
        if m:
            a,arrow,b,message=m.groups()
            for person in (a,b):
                if person not in [row[0] for row in people]:people.append((person,person))
            messages.append((a,b,_clean(message)))
    if not people or len(people)>12 or len(messages)>35:raise ValueError('Sequence diagram must include 1–12 participants and at most 35 messages')
    width=max(560,140+180*len(people));height=max(240,160+68*len(messages))
    out=[_svg_begin(width,height)]
    location={key:110+idx*180 for idx,(key,name) in enumerate(people)}
    for key,name in people:
        x=location[key]
        out.append(f'<rect x="{x-70}" y="30" width="140" height="50" rx="9" fill="#ebe9fb" stroke="#c1baec"/>')
        out.append(f'<text x="{x}" y="59" text-anchor="middle" fill="#343861" font-size="12" font-family="Arial,sans-serif">{html.escape(name)[:24]}</text>')
        out.append(f'<path d="M{x} 80 L{x} {height-40}" stroke="#ccd0e5" stroke-dasharray="5 6" fill="none"/>')
    for i,(a,b,message) in enumerate(messages):
        y=118+i*68;x1=location[a];x2=location[b]
        if x1==x2:x2=x1+45
        out.append(f'<path d="M{x1} {y} L{x2} {y}" stroke="#7765d5" stroke-width="2" marker-end="url(#arrow)" fill="none"/>')
        out.append(f'<text x="{(x1+x2)//2}" y="{y-10}" text-anchor="middle" fill="#343861" font-size="11" font-family="Arial,sans-serif">{html.escape(message)[:75]}</text>')
    return ''.join(out)+'</svg>'


def _svg_begin(width:int,height:int):
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="Reviewed diagram"><defs><marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="#8174c6"/></marker></defs><rect width="100%" height="100%" rx="16" fill="#f8f9ff"/>'''


def diagram_png(source:str)->bytes:
    import cairosvg
    return cairosvg.svg2png(bytestring=diagram_svg(source),scale=1.5)
