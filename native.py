import struct,hashlib

def patch_native(original,md):
    assert hashlib.sha256(original).hexdigest()=='4d23c00da1a4295a67864c5584f209f352a39665dc975f988d8302c8053ded6d'
    assert hashlib.sha256(md).hexdigest()=='cde95a55b7c65d0f734ab2b0d6a61d64ba9508b9f18bd6e91742fe3cad00cc5a'
    b=bytearray(original)
    BASE=0x180000000
    pe=struct.unpack_from('<I',b,60)[0]; nsec=struct.unpack_from('<H',b,pe+6)[0]; opts=struct.unpack_from('<H',b,pe+20)[0]
    sections=[]
    for i in range(nsec):
     p=pe+24+opts+i*40; vs,va,rs,ro=struct.unpack_from('<4I',b,p+8); sections.append((BASE+va,rs,ro))
    def off(va):
     for start,sz,raw in sections:
      if start<=va<start+sz:return raw+va-start
     raise ValueError(hex(va))
    changes=[]
    def patch(va,expected,new):
     assert len(new)==len(expected); p=off(va); assert b[p:p+len(expected)]==expected,(hex(va),b[p:p+len(expected)].hex(),expected.hex()); b[p:p+len(new)]=new;changes.append((va,len(new)))
    def patchrange(va,end,new,pad=0x90):
     assert len(new)<=end-va,(hex(va),len(new),end-va)
     p=off(va);patch(va,original[p:p+end-va],new+bytes([pad])*(end-va-len(new)))
    class Code:
     def __init__(self,va):self.va=va;self.data=bytearray();self.labels={};self.fix=[]
     def emit(self,s):self.data+=bytes.fromhex(s)
     def rel(self,s,target):
      self.emit(s);p=len(self.data);self.data+=b'\0'*4;self.fix.append((p,target,4))
     def short(self,s,target):
      self.emit(s);p=len(self.data);self.data+=b'\0';self.fix.append((p,target,1))
     def label(self,s):self.labels[s]=self.va+len(self.data)
     def dword_rel(self,target,base):self.fix.append((len(self.data),(target,base),4));self.data+=b'\0'*4
     def done(self):
      for p,t,n in self.fix:
       if isinstance(t,tuple):dest,base=t;d=dest-self.labels[base]
       else:d=(self.labels[t] if isinstance(t,str) else t)-(self.va+p+n)
       self.data[p:p+n]=d.to_bytes(n,'little',signed=True)
      return bytes(self.data)
    # Existing IL2CPP metadata usages: exact resource names, all initialized by the original runtime helper.
    LANG=[('English',0x182791050,4895),('Spanish',0x182789030,10122),('Catalan',0x1827c40e0,3641),('French',0x1827a82d8,5560),('German',0x1827acda0,5693)]
    lit,ls,ld,lds=struct.unpack_from('<4I',md,8)
    for name,va,idx in LANG:
     assert struct.unpack_from('<Q',original,off(va))[0]==0xa0000000|idx*2|1
     l,o=struct.unpack_from('<II',md,lit+idx*8);assert md[ld+o:ld+o+l].decode()==name
    last=len(LANG)-1
    GET=0x180444680; INIT=0x180283860
    # Preserve Windows x64 unwind prologue (push rbx; sub rsp, 0x20).
    c=Code(GET+6);c.emit(f'83 f9 {last:02x}');c.short('76','valid');c.emit('33 c9');c.label('valid');c.rel('48 8d 05','table');c.emit('48 63 1c 88 48 03 d8 48 8b cb');c.rel('e8',INIT);c.emit('48 8b 03 48 83 c4 20 5b c3');c.label('table')
    for _,va,_ in LANG:c.dword_rel(va,'table')
    patchrange(GET+6,0x1804446e6,c.done(),0xcc)
    # Reuse a single mapping in the three compiler-inlined paths. Existing stack frames and epilogues remain intact.
    for a,z in [(0x180443fa1,0x180443ff5),(0x1804441d1,0x180444225),(0x1804443af,0x180444403)]:
     c=Code(a);c.emit('8b cb 33 d2');c.rel('e8',GET);c.emit('48 8b f8');c.rel('e9',z);patchrange(a,z,c.done())
    # Saved language validation; original clamped all indices to English and Spanish only.
    for a in [0x180444723,0x18044415c,0x180444367]:patch(a,bytes.fromhex('83 f8 01'),bytes([0x83,0xf8,last]))
    for a in [0x180443f93,0x1804441c3,0x1804443a1]:patch(a,bytes.fromhex('83 fb 01'),bytes([0x83,0xfb,last]))
    for a in [0x180443f98,0x1804441c8,0x1804443a6]:patch(a,bytes.fromhex('bb 01 00 00 00'),bytes([0xbb,last,0,0,0]))
    # GetCurrentLanguageIndex: existing saved index is the authoritative value in all UI paths.
    # Retain original stack prologue for unwind information.
    c=Code(0x180444604);c.emit('33 c9');c.rel('e8',0x1804446f0);c.emit('48 83 c4 28 c3')
    patchrange(0x180444604,0x180444676,c.done())
    # Dropdown list length check and loop, replacing two unrolled OptionData additions.
    patch(0x1805125f9,bytes.fromhex('83 78 18 02'),bytes([0x83,0x78,0x18,len(LANG)]))
    c=Code(0x180512603)
    c.rel('48 8b 0d',0x1827b3960);c.rel('e8',0x180271490);c.rel('48 8b 15',0x18277be50);c.emit('48 8b c8 48 8b f0');c.rel('e8',0x180f77db0)
    c.emit('48 85 f6');c.rel('0f 84',0x18051279a);c.emit('33 db');c.label('loop')
    c.rel('48 8b 0d',0x18278fdf8);c.rel('e8',0x180271490);c.emit('48 8b e8 8b cb 33 d2');c.rel('e8',GET);c.emit('48 8b d0 45 33 c0 48 8b cd');c.rel('e8',0x1806c3560)
    c.rel('4c 8b 05',0x18277bee0);c.emit('48 8b d5 48 8b ce');c.rel('e8',0x180002e10);c.emit(f'ff c3 83 fb {len(LANG):02x}');c.short('72','loop')
    c.emit('48 8b 4f 48 48 85 c9');c.rel('0f 84',0x18051279a);c.emit('45 33 c0 48 8b d6');c.rel('e8',0x181db4500);c.rel('e9',0x1805126ab)
    patchrange(0x180512603,0x1805126ab,c.done())
    if True:
     # DarkensteinSaveBridge validates integer settings independently of LocalizationRuntime.
     # languageIndex alone must use the existing 0..4 clamp rather than the shared 0..1 clamp.
     ptr=0x1827a8670
     raw=struct.unpack_from('<Q',original,off(ptr))[0]
     idx=(raw&0x1fffffff)>>1
     l,o=struct.unpack_from('<II',md,lit+idx*8)
     assert md[ld+o:ld+o+l]==b'languageIndex'
     assert original[off(0x1805635a6):off(0x1805635a6)+14]==bytes.fromhex('85 db 78 4d 83 fb 04 7e 4c bb 04 00 00 00')
     assert original[off(0x1805635c1):off(0x1805635c1)+14]==bytes.fromhex('85 db 78 32 83 fb 01 7e 31 bb 01 00 00 00')
     va=0x180562d43
     patch(va,b'\x0f\x85'+struct.pack('<i',0x1805635c1-(va+6)),b'\x0f\x85'+struct.pack('<i',0x1805635a6-(va+6)))
    # DLC activation, visibility and loading guards are deliberately untouched.
    # No new PE sections, no relocation changes; file size and all other bytes preserved.
    assert len(b)==len(original)
    mask=bytearray(len(b))
    for va,n in changes:mask[off(va):off(va)+n]=b'\1'*n
    assert all(x==y or m for x,y,m in zip(b,original,mask))
    return bytes(b)
