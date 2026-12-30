"""A bounded lexical LangChain retriever and arithmetic evaluator; no eval()."""
import ast
import math
import operator
import re
import json
from pathlib import Path
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import Field
ROOT=Path(__file__).resolve().parents[1]
STOP=set('what how when where which who is are was were the a an of in to for on and or our i can do does should please tell me about it as this that with from by at my your company handbook much many long calculate compute plus minus times divided days order orders account customer customers support policy request number numbers page information exact'.split())
def words(s):
    return {x for x in re.findall(r'[a-z]+',s.lower()) if x not in STOP}
class CorpusRetriever(BaseRetriever):
    documents:list[Document]=Field(default_factory=list)
    def _get_relevant_documents(self,query,*,run_manager):
        q=words(query); ranked=[]
        for d in self.documents:
            tags=words(d.page_content.split(':',1)[0]); common=q & tags
            if tags and tags <= q:
                ranked.append((len(common)/max(1,len(tags)),len(common),d))
        ranked.sort(key=lambda x:(-x[0],-x[1],x[2].metadata['id']))
        if not ranked:return []
        return [d for score,n,d in ranked if score==ranked[0][0] and n==ranked[0][1]][:3]

def load_corpus(path=None):
    raw=json.loads(Path(path or ROOT/'data/corpus.json').read_text(encoding='utf-8'))
    if not isinstance(raw,list) or not 1<=len(raw)<=2000:raise ValueError('Invalid corpus')
    seen=set(); docs=[]
    for d in raw:
        if not isinstance(d,dict) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',d['id']) or d['id'] in seen or not isinstance(d['page'],int) or d['page']<1 or not isinstance(d['text'],str) or not 1<=len(d['text'])<=1200 or not isinstance(d['source'],str) or not 1<=len(d['source'])<=120:raise ValueError('Invalid corpus row')
        seen.add(d['id']);docs.append(Document(page_content=d['text'],metadata={k:d[k] for k in ('id','source','page')}))
    return CorpusRetriever(documents=docs)

def expression_from(question):
    percent=re.search(r'(\d+(?:\.\d+)?)\s*%\s*of\s*(\d+(?:\.\d+)?)',question,re.I)
    if percent:return f'({percent[1]}/100)*{percent[2]}'
    matches=re.findall(r'(?<![\w.])\d+(?:\.\d+)?(?:\s*[+*/-]\s*\d+(?:\.\d+)?)+',question)
    return matches[0] if matches else None

def calculate(expression):
    if not isinstance(expression,str) or len(expression)>100:raise ValueError('Invalid expression')
    tree=ast.parse(expression.strip(),mode='eval'); count=0
    ops={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}
    def visit(n,depth=0):
        nonlocal count
        count+=1
        if count>30 or depth>10:raise ValueError('Expression limit')
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):v=n.value
        elif isinstance(n,ast.BinOp) and type(n.op) in ops:v=ops[type(n.op)](visit(n.left,depth+1),visit(n.right,depth+1))
        elif isinstance(n,ast.UnaryOp) and type(n.op) in (ast.UAdd,ast.USub):v=visit(n.operand,depth+1)*(1 if isinstance(n.op,ast.UAdd) else -1)
        else:raise ValueError('Unsupported arithmetic')
        if not math.isfinite(v) or abs(v)>1e12:raise ValueError('Arithmetic range')
        return v
    return visit(tree.body)
