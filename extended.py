"""Resource catalog extension for the paid edition's exact Unity build."""
import struct, json, hashlib
from pathlib import Path
from assets import Assets, verify, parse_xml, textasset, sha, require

# Stable indexes 0..4, compatible with the earlier v1.0.0 build.
LANGUAGES=[('English','en'),('Spanish','es'),('Catalan','ca'),('French','fr'),('German','de'),('Italian','it'),('Portuguese','pt'),('Portuguese (Brazil)','pt-BR'),('Dutch','nl'),('Polish','pl'),('Russian','ru'),('Ukrainian','uk'),('Czech','cs'),('Hungarian','hu'),('Romanian','ro'),('Bulgarian','bg'),('Greek','el'),('Turkish','tr'),('Danish','da'),('Swedish','sv'),('Norwegian','no'),('Finnish','fi'),('Spanish (Latin America)','es-419'),('Indonesian','id'),('Malay','ms'),('Vietnamese','vi'),('Thai','th'),('Japanese','ja'),('Korean','ko'),('Chinese (Simplified)','zh-CN'),('Chinese (Traditional)','zh-TW'),('Arabic','ar')]
assert len(LANGUAGES)==32 and len({x[0] for x in LANGUAGES})==32
OFFICIAL={'English','Spanish','Catalan'}

def aligned(n,a=8):return (n+a-1)&~(a-1)
def u32(b,p):return struct.unpack_from('<I',b,p)[0]
def pstr(s):
 b=s.encode('utf-8');return struct.pack('<I',len(b))+b+b'\0'*(-len(b)%4)

# Existing embedded font data remains unchanged. Unity's dynamic font fallback can
# consult these installed Windows font family names for missing characters.
FONT_FALLBACKS=['Segoe UI','Arial','Tahoma','Leelawadee UI','Microsoft YaHei UI','Microsoft YaHei','Microsoft JhengHei UI','Microsoft JhengHei','Yu Gothic UI','Meiryo','Malgun Gothic','Arial Unicode MS','Noto Sans Arabic','Noto Sans Thai','Noto Sans CJK SC','Noto Sans CJK TC','Noto Sans CJK JP','Noto Sans CJK KR']
def font_fallbacks(a):
 objects={};expected={2623:'DejaVu Serif',2624:'DejaVu Serif',2625:'DejaVu Serif',2626:'DejaVu Serif',2627:'Perfect DOS VGA 437',2628:'DejaVu Serif',2629:'Liberation Sans',2630:'DejaVu Serif'}
 for off,size,pid,tid,_ in a.records:
  if pid not in expected:continue
  require(tid==11,'Unexpected font object type');data=a.data[a.start+off:a.start+off+size];name=expected[pid];pattern=struct.pack('<I',1)+pstr(name);p=data.rfind(pattern)
  require(p>len(data)-256 and p>=0,'Unknown font-name array')
  q=p+len(pattern);n=u32(data,q);require(q+4+n*12+6==len(data),'Unexpected font fallback structure')
  names=[name]+[x for x in FONT_FALLBACKS if x!=name]
  objects[pid]=data[:p]+struct.pack('<I',len(names))+b''.join(pstr(x) for x in names)+data[q:]
 require(set(objects)==set(expected),'Missing original fonts');return objects

def extend_resources(original,folder):
 a=Assets(original); replacements={}; additions=[]; ids={n:p for n,(p,_) in a.languages.items()}; nextid=max(r[2] for r in a.records)+1
 for n,code in LANGUAGES:
  mapping=json.loads((folder/(code+'.json')).read_text(encoding='utf-8'))
  require(set(mapping)==set(a.source),f'Invalid keys: {code}')
  if n in OFFICIAL:
   require(mapping==parse_xml(a.languages[n][1]),f'Official translation differs: {code}');continue
  verify(a.source,mapping);xml=a.xml(mapping)
  if n in ids:replacements[n]=xml
  else:
   ids[n]=nextid;nextid+=1;additions.append((ids[n],textasset(n,xml)))
 old=a.rebuild(replacements, font_fallbacks(a));ds=a.start;countpos=8002;tableend=max(r[4] for r in a.records)+24;meta=struct.unpack_from('>I',old,20)[0];metaend=48+meta
 require(tableend<=metaend<=ds,'Unexpected metadata layout')
 require(not any(old[metaend:ds]),'Nonzero metadata padding')
 tail=bytearray(old[ds:]);newtable=bytearray()
 for pid,obj in additions:
  tail.extend(b'\0'*(-len(tail)%8));off=len(tail);tail.extend(obj)
  newtable.extend(struct.pack('<qQIi',pid,off,len(obj),5))
 header=bytearray(old[:tableend]+newtable+old[tableend:metaend]);newmeta=meta+len(newtable);newds=aligned(48+newmeta,16)
 header.extend(b'\0'*(newds-len(header)));struct.pack_into('<I',header,countpos,len(a.records)+len(additions));struct.pack_into('>IQQ',header,20,newmeta,newds+len(tail),newds)
 result=bytes(header+tail)
 # Independently validate the appended table and every old/new object.
 rows={};p=8006
 for _ in range(u32(result,countpos)):
  p=aligned(p,4);pid,off,size,tid=struct.unpack_from('<qQIi',result,p);p+=24;require(pid not in rows and off%8==0 and off+size<=len(tail),'Invalid new record');rows[pid]=(off,size,tid)
 require(p==tableend+len(newtable),'Object table size mismatch')
 for off,size,pid,tid,rec in a.records:
  oo,ss=struct.unpack_from('<QI',old,rec+8);no,ns,nt=rows[pid];require((oo,ss,tid)==(no,ns,nt),'Original object metadata altered');require(result[newds+no:newds+no+ns]==old[ds+oo:ds+oo+ss],'Original object payload altered')
 for n,code in LANGUAGES:
  off,size,tid=rows[ids[n]];o=result[newds+off:newds+off+size];ln=u32(o,0);require(o[4:4+ln].decode()==n and tid==5,'Incorrect TextAsset name');q=aligned(4+ln,4);length=u32(o,q);actual=parse_xml(o[q+4:q+4+length]);expected=json.loads((folder/(code+'.json')).read_text(encoding='utf-8'));require(actual==expected,f'Incorrect XML: {n}')
 return result,ids

def extend_catalog(original,ids):
 ds=struct.unpack_from('>Q',original,32)[0];require(ds==1264 and len(original)==1873884,'Unexpected globalgamemanagers format')
 rec=776;pid,off,size,tid=struct.unpack_from('<qQIi',original,rec);require((pid,off,size,tid)==(13,148584,1723100,12),'Unexpected resource manager')
 start=ds+off;obj=original[start:start+size];n=u32(obj,0);require(n==179,'Unexpected resource catalog count');p=4; entries=[]
 for i in range(n):
  ln=u32(obj,p);name=obj[p+4:p+4+ln].decode();p=aligned(p+4+ln,4);fi,path=struct.unpack_from('<iq',obj,p);p+=12;entries.append((name,fi,path))
 additions=[]
 for name,path in ids.items():
  k='languages/'+name.lower(); matches=[(fi,pid) for key,fi,pid in entries if key==k]
  if matches:require(matches==[(5,path)],f'Unexpected resource path: {name}')
  else:additions.append((k,5,path))
 newcount=len(entries)+len(additions);require(newcount==202,'Unexpected extended catalog count')
 # Preserve duplicate original keys and their exact ordering; insert new paths in sorted position.
 for item in sorted(additions):
  i=next((i for i,e in enumerate(entries) if e[0]>item[0]),len(entries));entries.insert(i,item)
 catalog=struct.pack('<I',newcount)+b''.join(pstr(k)+struct.pack('<iq',fi,pid) for k,fi,pid in entries)
 newobj=catalog+obj[p:];delta=len(newobj)-len(obj);pad=(-delta)%8
 head=bytearray(original[:ds]);struct.pack_into('<I',head,rec+16,len(newobj))
 for i in range(18):
  r=488+i*24;id_,o,s,t=struct.unpack_from('<qQIi',head,r)
  if o>off:struct.pack_into('<Q',head,r+8,o+delta+pad)
 result=head+original[ds:start]+newobj+b'\0'*pad+original[start+size:];struct.pack_into('>Q',result,24,len(result))
 for i in range(18):
  r=488+i*24;id_,o,s,t=struct.unpack_from('<qQIi',original,r);id2,o2,s2,t2=struct.unpack_from('<qQIi',result,r);require((id_,t)==(id2,t2),'Unexpected changed object metadata')
  if id_!=13:require(s==s2 and original[ds+o:ds+o+s]==result[ds+o2:ds+o2+s2],'Unrelated manager object changed')
 return bytes(result)

def patch_native_32(original,metadata):
 from native import patch_native
 b=bytearray(patch_native(original,metadata));BASE=0x180000000
 pe=u32(b,60);opt=pe+24;num=struct.unpack_from('<H',b,pe+6)[0];sh=opt+struct.unpack_from('<H',b,pe+20)[0]
 sections=[]
 for i in range(num):
  p=sh+i*40;vs,rva,rs,ro=struct.unpack_from('<IIII',b,p+8);sections.append((rva,vs,rs,ro))
 def off(va):
  r=va-BASE
  for v,vs,rs,ro in sections:
   if v<=r<v+rs:return ro+r-v
  raise ValueError(f'Unmapped VA {va:x}')
 def patch(va,old,new):
  assert len(old)==len(new);p=off(va);assert b[p:p+len(old)]==old,(hex(va),b[p:p+len(old)].hex(),old.hex());b[p:p+len(new)]=new
 def rel(va,end):return struct.pack('<i',end-va)
 # Add a new section; existing PE sections and their offsets stay unchanged.
 sa,fa=struct.unpack_from('<II',b,opt+32);rva=aligned(max(v+max(vs,rs) for v,vs,rs,ro in sections),sa);raw=aligned(len(b),fa);newva=BASE+rva
 assert num==7 and sh+(num+1)*40<=u32(b,opt+60) and raw==len(b)
 names=b''.join(n.encode('ascii').ljust(32,b'\0') for n,_ in LANGUAGES);assert len(names)==1024
 # Dedicated clamp: languageIndex alone gets range 0..31, without touching shared save validators.
 cv=newva+len(names);clamp=bytes.fromhex('85 db')+b'\x0f\x88'+rel(cv+8,0x1805635f7)+bytes.fromhex('83 fb 1f 7e 05 bb 1f 00 00 00')+b'\xe9'+rel(cv+23,0x1805635fb)
 assert len(clamp)==23
 section=names+clamp;rs=aligned(len(section),fa)
 newhdr=struct.pack('<8sIIIIIIHHI',b'.dklang\0',len(section),rva,rs,raw,0,0,0,0,0x60000020)
 b[sh+num*40:sh+(num+1)*40]=newhdr;struct.pack_into('<H',b,pe+6,num+1);struct.pack_into('<I',b,opt+56,aligned(rva+len(section),sa));struct.pack_into('<I',b,opt+4,u32(b,opt+4)+rs);b.extend(section+b'\0'*(rs-len(section)))
 # Existing function prologue/unwind are kept; call the existing IL2CPP string constructor.
 start=0x180444686;end=0x1804446e6
 c=bytearray(bytes.fromhex('83 f9 1f 76 02 33 c9 48 8d 05'));c+=rel(start+len(c)+4,newva);c+=bytes.fromhex('c1 e1 05 48 8d 0c 08');c+=b'\xe8';c+=rel(start+len(c)+4,0x1802f70a0);c+=bytes.fromhex('48 83 c4 20 5b c3');p=off(start);assert len(c)<=end-start;b[p:p+end-start]=c+b'\xcc'*(end-start-len(c))
 for va in [0x180444723,0x18044415c,0x180444367]:patch(va,b'\x83\xf8\x04',b'\x83\xf8\x1f')
 for va in [0x180443f93,0x1804441c3,0x1804443a1]:patch(va,b'\x83\xfb\x04',b'\x83\xfb\x1f')
 for va in [0x180443f98,0x1804441c8,0x1804443a6]:patch(va,b'\xbb\x04\x00\x00\x00',b'\xbb\x1f\x00\x00\x00')
 patch(0x1805125f9,b'\x83\x78\x18\x05',b'\x83\x78\x18\x20')
 a,z=off(0x180512603),off(0x1805126ab);needle=b'\xff\xc3\x83\xfb\x05';ix=b.find(needle,a,z);assert ix>=0 and b.find(needle,ix+1,z)<0;b[ix+4]=32
 va=0x180562d43;patch(va,b'\x0f\x85'+rel(va+6,0x1805635a6),b'\x0f\x85'+rel(va+6,cv))
 # The old shared clamp for unrelated settings stays at four.
 assert b[off(0x1805635a6):off(0x1805635a6)+14]==original[off(0x1805635a6):off(0x1805635a6)+14]
 return bytes(b)
