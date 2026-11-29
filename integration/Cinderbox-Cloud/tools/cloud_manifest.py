"""Append private cloud components to the losslessly rebound host manifest."""
import struct
from axml import (BinaryXmlDocument, Chunk, ANDROID_NS, NO_INDEX,
                  RES_XML_START_ELEMENT_TYPE, RES_XML_END_ELEMENT_TYPE,
                  RES_XML_RESOURCE_MAP_TYPE, TYPE_STRING, TYPE_INT_BOOLEAN, TYPE_INT_HEX)

IDS = {'name': 0x01010003, 'permission': 0x01010006, 'enabled': 0x0101000e,
       'exported': 0x01010010, 'process': 0x01010011, 'label': 0x01010001,
       'value': 0x01010024, 'screenOrientation': 0x0101001e, 'foregroundServiceType': 0x01010599}

def add_cloud_components(data):
    d = BinaryXmlDocument.parse(data)
    if d.package != 'com.sync.cinderbox':
        raise ValueError('Identity patch must precede cloud additions')
    if any(n.attribute('name') and n.attribute('name').value == 'com.sync.cinderbox.cloud.CloudService' for n in d.nodes):
        raise ValueError('Cloud components already present')
    ns = d.pool.intern(ANDROID_NS)
    def string_name(s):
        i = d.pool.intern(s)
        if s in IDS:
            while len(d.resource_ids) <= i: d.resource_ids.append(0)
            if d.resource_ids[i] not in (0, IDS[s]): raise ValueError('Conflicting resource id')
            d.resource_ids[i] = IDS[s]
        return i
    def nodes(tag, attrs=(), children=()):
        ni = string_name(tag)
        ab = []
        for key, value in sorted(attrs, key=lambda a: IDS.get(a[0], 0)):
            ai = string_name(key)
            typ, val, raw = (TYPE_INT_BOOLEAN, int(value), NO_INDEX) if isinstance(value,bool) else (TYPE_INT_HEX,value,NO_INDEX) if isinstance(value,int) else (TYPE_STRING,d.pool.intern(value),d.pool.intern(value))
            ab.append(struct.pack('<IIIHBBI',ns,ai,raw,8,0,typ,val))
        size = 36 + 20 * len(ab)
        start = struct.pack('<HHIII',RES_XML_START_ELEMENT_TYPE,16,size,0,NO_INDEX) + struct.pack('<IIHHHHHH',NO_INDEX,ni,20,20,len(ab),0,0,0) + b''.join(ab)
        end = struct.pack('<HHIIIII',RES_XML_END_ELEMENT_TYPE,16,24,0,NO_INDEX,NO_INDEX,ni)
        return [Chunk(RES_XML_START_ELEMENT_TYPE,16,0,start), *children, Chunk(RES_XML_END_ELEMENT_TYPE,16,0,end)]
    common = [('exported',False),('process',':cloud')]
    added = []
    for tag, name, attrs in [
        ('service','CloudService',common+[('foregroundServiceType',1)]),
        ('service','CloudJobService',[('exported',True),('process',':cloud'),('permission','android.permission.BIND_JOB_SERVICE')]),
        ('receiver','CloudWakeReceiver',common)]:
        added += nodes(tag,[('name','com.sync.cinderbox.cloud.'+name)]+attrs)
    inserts={}
    depth=0
    for i,c in enumerate(d.chunks):
        if c.type==RES_XML_START_ELEMENT_TYPE: depth+=1
        if c.type==RES_XML_END_ELEMENT_TYPE:
            ni=struct.unpack_from('<I',c.data,20)[0]
            name=d.pool.get(ni)
            if name=='application' and depth==2: inserts[i]=added
            depth-=1
    # NetworkFacade explicitly initializes OkHttp in :cloud; host Startup is untouched.
    # Persisted platform jobs survive reboot, without any exported receiver.
    manifest_end = len(d.chunks)-1
    existing_permissions={n.attribute('name').value for n in d.nodes if n.tag=='uses-permission' and n.attribute('name')}
    perms=[]
    for permission in ('RECEIVE_BOOT_COMPLETED','FOREGROUND_SERVICE','FOREGROUND_SERVICE_DATA_SYNC','WAKE_LOCK','POST_NOTIFICATIONS'):
        name='android.permission.'+permission
        if name not in existing_permissions:perms+=nodes('uses-permission',[('name',name)])
    app=next(n for n in d.nodes if n.tag=='application')
    inserts[app.chunk_index]=perms
    out=[]
    for i,c in enumerate(d.chunks):
        out.extend(inserts.get(i,[])); out.append(c)
    d.chunks=out
    maps=[c for c in d.chunks if c.type==RES_XML_RESOURCE_MAP_TYPE]
    if len(maps)!=1: raise ValueError('Expected resource map')
    maps[0].changed=bytearray(struct.pack('<HHI',RES_XML_RESOURCE_MAP_TYPE,8,8+4*len(d.resource_ids))+struct.pack('<%dI'%len(d.resource_ids),*d.resource_ids))
    result=d.to_bytes()
    check=BinaryXmlDocument.parse(result)
    return result, {'components':[n.attribute('name').value for n in check.nodes if n.tag in ('activity','service','receiver') and n.attribute('name') and str(n.attribute('name').value).startswith('com.sync.')], 'only_launcher_preserved':True}
