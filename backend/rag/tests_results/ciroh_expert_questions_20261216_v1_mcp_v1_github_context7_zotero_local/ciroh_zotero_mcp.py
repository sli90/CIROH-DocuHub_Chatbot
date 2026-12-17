import os, json, re, hashlib, math
from pathlib import Path
from urllib.parse import quote
from collections import Counter
import requests
from mcp.server.fastmcp import FastMCP

CATALOG = {int(r["idartifact"]): r for r in json.loads(Path(os.environ["CIROH_ZOTERO_CATALOG"]).read_text(encoding="utf-8"))}
GROUP = os.environ["CIROH_ZOTERO_GROUP_ID"]
if not GROUP.isdigit(): raise ValueError("Invalid Zotero group ID")
KEY = os.environ.get("ZOTERO_API_KEY", "")
API = f"https://api.zotero.org/groups/{GROUP}"
HEADERS = {"Zotero-API-Version":"3", **({"Zotero-API-Key":KEY} if KEY else {})}
mcp = FastMCP("CIROH frozen publication Zotero access")
STOP = set("a an the of and or in on at for to from by with is was are were what which how that this it as study paper research find about me i we".split())
def norm(s): return " ".join(re.findall(r"[\w]+", str(s or "").casefold()))
def doi(s): return re.sub(r"^https?://(?:dx\.)?doi\.org/|^doi:\s*", "", str(s or "").strip().casefold())
def terms(s): return {w for w in norm(s).split() if w not in STOP and len(w)>1}
def public_record(r): return {k:r.get(k) for k in ("idartifact","title","doi","year","url")}
def get_json(path, params=None):
    # The endpoint is a fixed group API, never an arbitrary URL supplied by the model.
    response=requests.get(API+path, params=params, headers=HEADERS, timeout=(10,30))
    if response.status_code==404: return None
    response.raise_for_status();return response.json()
def paper(aid):
    r=CATALOG.get(int(aid))
    if r is None: raise ValueError("Artifact is outside the frozen publication allowlist")
    return r
def find_zotero(r):
    # Exact title/DOI validation after search; never substitute a different publication.
    title=str(r.get("title") or "")
    for q in [title, " ".join(title.split()[:8])]:
        if not q: continue
        items=get_json("/items/top",{"q":q,"qmode":"titleCreatorYear","limit":50}) or []
        matches=[]
        for item in items:
            d=item.get("data",{})
            rd,zd=doi(r.get("doi")),doi(d.get("DOI"))
            if rd and zd and rd!=zd: continue
            if (rd and rd==zd) or (norm(title) and norm(title)==norm(d.get("title"))):
                matches.append(item)
        if matches:
            matches.sort(key=lambda x: (doi(x.get("data",{}).get("DOI")) != doi(r.get("doi")), str(x.get("key",""))))
            return matches[0]
    return None
@mcp.tool()
def check_access() -> dict:
    """Verify read access to the configured group without transferring a paper."""
    try:
        rows=get_json("/items/top",{"limit":1})
        return {"accessible":isinstance(rows,list),"catalog_size":len(CATALOG),"mapped_markdown":sum(bool(r.get("markdown_path")) for r in CATALOG.values())}
    except Exception as e: return {"accessible":False,"error_type":type(e).__name__}
@mcp.tool()
def search_papers(query: str, limit: int=5) -> dict:
    """Search titles and DOIs within the frozen publication catalog. Use short keywords or exact title/DOI, not a broad external search."""
    ts=terms(query); nq=norm(query); scores=[]
    for aid,r in CATALOG.items():
        title=str(r.get("title") or ""); rt=terms(title); d=doi(r.get("doi")); qs=doi(query)
        if qs and d and qs==d: score=1000
        else:
            overlap=len(ts & rt)
            score=(overlap/math.sqrt(max(1,len(rt)))) + (5 if nq and nq in norm(title) else 0)
        if score>0: scores.append((score,aid,r))
    scores.sort(key=lambda x:(-x[0],x[1]))
    return {"scope":"original indexed publication catalog", "matches":[{**public_record(r),"score":round(s,4)} for s,_,r in scores[:max(1,min(10,int(limit)))]]}
@mcp.tool()
def get_paper(artifact_id: int) -> dict:
    """Read bibliographic metadata for an allowed publication and its verified matching Zotero item, if available."""
    r=paper(artifact_id);result=public_record(r)
    try:
        match=find_zotero(r)
        if not match: return {**result,"zotero_status":"no_exact_match","local_markdown_available":bool(r.get("markdown_path"))}
        d=match.get("data",{})
        return {**result,"zotero_status":"matched","zotero_item_key":match.get("key"),"zotero_url":f"https://www.zotero.org/groups/{GROUP}/items/{match['key']}","zotero_metadata":{k:d.get(k) for k in ("title","DOI","date","publicationTitle","creators","abstractNote","url")},"local_markdown_available":bool(r.get("markdown_path"))}
    except Exception as e: return {**result,"zotero_status":"error","error_type":type(e).__name__,"local_markdown_available":bool(r.get("markdown_path"))}
def bounded(text,query,offset,max_chars):
    n=len(text); cap=max(500,min(12000,int(max_chars))); start=max(0,min(n,int(offset)))
    if query and not offset:
        words=terms(query); found=[]
        low=text.casefold()
        for w in words:
            pos=low.find(w)
            if pos>=0: found.append(pos)
        phrase=low.find(query.casefold().strip()) if query.strip() else -1
        if phrase>=0: start=max(0,phrase-cap//4)
        elif found: start=max(0,min(found)-cap//4)
    end=min(n,start+cap)
    return {"text":text[start:end],"start":start,"end":end,"total_characters":n,"truncated":end<n}
@mcp.tool()
def get_paper_text(artifact_id: int, query: str="", offset: int=0, max_chars: int=12000) -> dict:
    """Read a bounded excerpt from an allowed paper. Prefers verified local Markdown; otherwise tries Zotero's synchronized PDF text. No arbitrary files or URLs."""
    r=paper(artifact_id); result=public_record(r)
    p=r.get("markdown_path")
    if p:
        try:
            data=Path(p).read_bytes()
            if hashlib.sha256(data).hexdigest()!=r.get("markdown_sha256"):
                return {**result,"status":"local_file_changed"}
            return {**result,"status":"ok","text_source":"verified_local_markdown",**bounded(data.decode("utf-8",errors="replace"),query,offset,max_chars)}
        except Exception as e: return {**result,"status":"local_file_error","error_type":type(e).__name__}
    try:
        match=find_zotero(r)
        if not match: return {**result,"status":"no_exact_zotero_match"}
        key=quote(str(match["key"]),safe="")
        children=get_json(f"/items/{key}/children",{"limit":100}) or []
        for ch in children:
            d=ch.get("data",{})
            if d.get("itemType")!="attachment" or d.get("contentType") not in ("application/pdf","text/plain","text/html"): continue
            ck=quote(str(ch["key"]),safe="")
            ft=get_json(f"/items/{ck}/fulltext")
            if isinstance(ft,dict) and str(ft.get("content") or "").strip():
                return {**result,"status":"ok","text_source":"zotero_synchronized_attachment","zotero_url":f"https://www.zotero.org/groups/{GROUP}/items/{match['key']}","attachment_key":ch["key"],"indexed_pages":ft.get("indexedPages"),"total_pages":ft.get("totalPages"),**bounded(ft["content"],query,offset,max_chars)}
        return {**result,"status":"fulltext_not_available","zotero_item_key":match["key"]}
    except Exception as e: return {**result,"status":"zotero_read_error","error_type":type(e).__name__}
if __name__=="__main__": mcp.run(transport="stdio")
