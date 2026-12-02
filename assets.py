#!/usr/bin/env python3
"""Unity TextAsset reader/rebuilder for the exact audited Darkenstein 3D build."""
import argparse
import collections
import hashlib
import json
import pathlib
import re
import struct
import sys
import time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

HERE = pathlib.Path(__file__).resolve().parent
ORIGINAL = 'f789c9dc81b7778e7a991142229f13681ee878171b310d104cd10a04d681ce54'
LANG = {
 'arabic': ('العربية','ar'), 'bulgarian': ('Български','bg'),
 'schinese': ('简体中文','zh-CN'), 'tchinese': ('繁體中文','zh-TW'),
 'czech': ('Čeština','cs'), 'danish': ('Dansk','da'), 'dutch': ('Nederlands','nl'),
 'english': ('English','en'), 'finnish': ('Suomi','fi'), 'french': ('Français','fr'),
 'german': ('Deutsch','de'), 'greek': ('Ελληνικά','el'), 'hungarian': ('Magyar','hu'),
 'indonesian': ('Bahasa Indonesia','id'), 'italian': ('Italiano','it'),
 'japanese': ('日本語','ja'), 'koreana': ('한국어','ko'), 'malay': ('Bahasa Melayu','ms'),
 'norwegian': ('Norsk','no'), 'polish': ('Polski','pl'), 'portuguese': ('Português (Portugal)','pt-PT'),
 'brazilian': ('Português (Brasil)','pt-BR'), 'romanian': ('Română','ro'), 'russian': ('Русский','ru'),
 'spanish': ('Español (España)','es'), 'latam': ('Español (Latinoamérica)','es-419'),
 'swedish': ('Svenska','sv'), 'thai': ('ไทย','th'), 'turkish': ('Türkçe','tr'),
 'ukrainian': ('Українська','uk'), 'vietnamese': ('Tiếng Việt','vi'),
 'catalan': ('Català','ca'),
}
# 31 Steam platform languages (including Arabic) plus the game’s Catalan.
OFFICIAL = {'english':'English','spanish':'Spanish','catalan':'Catalan'}
OBSOLETE = {'french':'French','german':'German','dutch':'Dutch','italian':'Italian','portuguese':'Portuguese','japanese':'Japanese'}
NAMES = set(OFFICIAL.values()) | set(OBSOLETE.values())
TOKENS = re.compile(r'\{[^{}]+\}|<[^<>]+>|\r\n|\r|\n|\t| {6,}|(?<!\w)[+-]?\d+(?:[.,]\d+)?[ \u00a0\u202f]?%')
XML_ROW = re.compile(rb'(<Text\s+key="([^"]+)"\s+text=")([^"]*)("\s*/>)')

def sha(data): return hashlib.sha256(data).hexdigest()
def require(ok, message):
    if not ok: raise ValueError(message)
def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name+'.tmp')
    try:
        with tmp.open('wb') as f: f.write(data); f.flush()
        tmp.replace(path)
    finally:
        if tmp.exists(): tmp.unlink()
def jsonwrite(path, obj): atomic(path, json.dumps(obj, ensure_ascii=False, indent=2).encode('utf-8'))
def parse_xml(raw):
    rows = [(x.get('key'), x.get('text')) for x in ET.fromstring(raw).findall('Text')]
    require(all(k is not None and v is not None for k,v in rows), 'Incomplete XML')
    return dict(rows)
def textasset(name, raw):
    n=name.encode('utf-8'); b=struct.pack('<I',len(n))+n; b+=b'\0'*(-len(b)%4)
    b+=struct.pack('<I',len(raw))+raw; b+=b'\0'*(-len(b)%4); return b

class Assets:
    def __init__(self, data):
        require(sha(data)==ORIGINAL, 'Unsupported resources.assets version; restore the original file from the supported build.')
        self.data=data; self.start=struct.unpack_from('>Q',data,32)[0]
        require(self.start==0xcefa0 and struct.unpack_from('>Q',data,24)[0]==len(data),'Unexpected Unity header')
        n=struct.unpack_from('<I',data,8002)[0]; require(n==34884,'Unknown object table')
        self.records=[]; self.languages={}; p=8006
        for _ in range(n):
            p=(p+3)&~3; path,off,size,tid=struct.unpack_from('<qQIi',data,p)
            self.records.append((off,size,path,tid,p)); p+=24
            if tid!=5: continue
            a=self.start+off; ln=struct.unpack_from('<I',data,a)[0]; name=data[a+4:a+4+ln].decode('utf-8'); q=(a+4+ln+3)&~3
            length=struct.unpack_from('<I',data,q)[0]; end=q+4+length
            require((end+3)&~3==a+size,'Invalid TextAsset')
            if name in NAMES: self.languages[name]=(path,data[q+4:end])
        self.records.sort()
        require(set(self.languages)==NAMES,'Original languages missing')
        require(all(o%8==0 for o,_,_,_,_ in self.records),'Unexpected alignment')
        require(all(x[0]+x[1]<=y[0] for x,y in zip(self.records,self.records[1:])),'Overlapping objects')
        self.template=self.languages['English'][1]; self.source=parse_xml(self.template)
        require(len(self.source)==1115,'Unexpected key count')
        self.signature=sha(self.template)
    def xml(self, mapping):
        require(set(mapping)==set(self.source),'Translation keys differ')
        def sub(m):
            k=m[2].decode('utf-8'); value=escape(mapping[k],{'"':'&quot;','\n':'&#10;','\r':'&#13;','\t':'&#9;'})
            return m[1]+value.encode('utf-8')+m[4]
        raw,n=XML_ROW.subn(sub,self.template)
        require(n==len(self.source) and parse_xml(raw)==mapping,'XML serialization failed')
        return raw
    def rebuild(self, replacements, raw_objects=None):
        data=self.data; start=self.start; objs={self.languages[k][0]:textasset(k,v) for k,v in replacements.items()}
        objs.update(raw_objects or {})
        head=bytearray(data[:start]); tail=bytearray(); cursor=delta=0
        for off,size,path,tid,p in self.records:
            if path not in objs:
                struct.pack_into('<Q',head,p+8,off+delta); continue
            tail.extend(data[start+cursor:start+off]); newoff=off+delta
            require(len(tail)==newoff,'Inconsistent offset'); obj=objs[path]; tail.extend(obj)
            struct.pack_into('<QI',head,p+8,newoff,len(obj)); pad=(size-len(obj))%8
            tail.extend(b'\0'*pad); delta+=len(obj)+pad-size; cursor=off+size
        tail.extend(data[start+cursor:]); result=head+tail; struct.pack_into('>Q',result,24,len(result))
        require(len(result)==len(data)+delta,'Inconsistent size')
        for off,size,path,tid,p in self.records:
            no,ns=struct.unpack_from('<QI',result,p+8); payload=result[start+no:start+no+ns]
            require(no%8==0,'Alignment lost')
            require(payload==objs[path] if path in objs else ns==size and payload==data[start+off:start+off+size],f'Object altered: {path}')
        return bytes(result)

def protected(text):
    return collections.Counter(re.sub(r"[ \u00a0\u202f]+%$", "%", t) if t.endswith("%") else t for t in TOKENS.findall(text))
def valid(source, target):
    return isinstance(target,str) and (bool(target.strip()) or not source.strip()) and protected(source)==protected(target)

def verify(source, mapping):
    require(set(source)==set(mapping),'Missing or extra keys')
    bad=[k for k,v in source.items() if not valid(v,mapping[k])]
    require(not bad, 'Changed variables, percentages, spaces or line breaks: '+', '.join(bad[:12]))

