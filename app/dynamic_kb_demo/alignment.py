"""Conservative one-to-one content/structure/visual alignment for revision IDs."""
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path
from PIL import Image
from .core import norm

MINIMUM=.60
MARGIN=.12


def shingles(text):
    text=norm(text).casefold()
    return {text[i:i+3] for i in range(max(1,len(text)-2))} if text else set()


def maximum_assignment(scores):
    """Rectangular Hungarian assignment; zero-weight dummies allow unmatched rows."""
    if not scores or not scores[0]:return {}
    n=len(scores);old_count=len(scores[0]);m=old_count+n
    u=[0.]*(n+1);v=[0.]*(m+1);p=[0]*(m+1);way=[0]*(m+1)
    for i in range(1,n+1):
        p[0]=i;j0=0;minimum=[float('inf')]*(m+1);used=[False]*(m+1)
        while True:
            used[j0]=True;i0=p[j0];delta=float('inf');j1=0
            for j in range(1,m+1):
                if used[j]:continue
                score=scores[i0-1][j-1] if j<=old_count else 0.
                current=1-score-u[i0]-v[j]
                if current<minimum[j]:minimum[j]=current;way[j]=j0
                if minimum[j]<delta:delta=minimum[j];j1=j
            for j in range(m+1):
                if used[j]:u[p[j]]+=delta;v[j]-=delta
                else:minimum[j]-=delta
            j0=j1
            if p[j0]==0:break
        while True:
            j1=way[j0];p[j0]=p[j1];j0=j1
            if j0==0:break
    return {p[j]-1:j-1 for j in range(1,old_count+1) if p[j]}


def suggestions(old,new,resolutions,reserved):
    occupied={v for v in resolutions.values() if v!='new'}|reserved
    old_counts=Counter((n['kind'],n['source_hash']) for n in old)
    new_counts=Counter((n['kind'],n['source_hash']) for n in new)
    pending=[n for n in new if n['id'] not in resolutions and not(old_counts[(n['kind'],n['source_hash'])] and new_counts[(n['kind'],n['source_hash'])])]
    choices={};ambiguous={};hashes={}
    def visual(n):
        path=n.get('image_path')
        if not path or not Path(path).exists():return None
        if path not in hashes:
            with Image.open(path) as im:values=list(im.convert('L').resize((8,8)).getdata())
            avg=sum(values)/64;hashes[path]=[x>=avg for x in values]
        return hashes[path]
    for kind in {n['kind'] for n in pending}:
        candidates=[n for n in old if n['kind']==kind and n['id'] not in occupied]
        incoming=[n for n in pending if n['kind']==kind]
        if not candidates:continue
        if max(len(candidates),len(incoming))>180:
            for n in incoming:ambiguous[n['id']]=('变化候选较多，请按章节核对，不能自动继承旧标识',[(0,o) for o in candidates[:6]])
            continue
        scores=[]
        for i,n in enumerate(incoming):
            row=[]
            for j,o in enumerate(candidates):
                a,b=shingles(n['text']),shingles(o['text']);text=len(a&b)/max(1,len(a|b))
                title=SequenceMatcher(None,n.get('section',''),o.get('section','')).ratio()
                position=SequenceMatcher(None,n.get('location',''),o.get('location','')).ratio()
                order=1-abs(i/max(1,len(incoming)-1)-j/max(1,len(candidates)-1))
                structure=.45*title+.35*position+.20*order
                va,vb=visual(n),visual(o) if kind=='image' else None
                if kind=='image' and va is not None and vb is not None:
                    similarity=1-sum(x!=y for x,y in zip(va,vb))/64
                    score=.55*similarity+.25*structure+.20*text if a and b else .70*similarity+.30*structure
                else:score=.75*text+.25*structure
                row.append(score)
            scores.append(row)
        assigned=maximum_assignment(scores)
        for i,n in enumerate(incoming):
            ranked=sorted(range(len(candidates)),key=lambda j:(-scores[i][j],candidates[j]['id']))
            plausible=[j for j in ranked if scores[i][j]>=MINIMUM]
            if not plausible:continue
            best=ranked[0];column=sorted(range(len(incoming)),key=lambda k:(-scores[k][best],incoming[k]['id']))
            gap=scores[i][best]-(scores[i][ranked[1]] if len(ranked)>1 else 0)
            other_gap=scores[i][best]-(scores[column[1]][best] if len(column)>1 else 0)
            if assigned.get(i)==best and column[0]==i and gap>=MARGIN and other_gap>=MARGIN:
                choices[n['id']]=candidates[best]
            else:ambiguous[n['id']]=('联合匹配未通过双侧最佳/分差检查，请核对所属章节及新旧对应关系',[(round(scores[i][j],4),candidates[j]) for j in plausible[:6]])
    return choices,ambiguous
