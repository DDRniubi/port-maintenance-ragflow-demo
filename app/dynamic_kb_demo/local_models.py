"""Pinned CPU ONNX models for real local dense/visual retrieval and learned reranking."""
import json
from pathlib import Path
import threading
from functools import lru_cache
import importlib.util
import inspect
import numpy as np
from PIL import Image, ImageOps
from .core import digest, read, write as raw_write

ROOT=Path(__file__).resolve().parents[1]
MODEL=ROOT/'models/kb_local'
CACHE=ROOT/'outputs/local_model_cache'
LOCK=threading.RLock()
SESSIONS={};TOKENIZERS={}

@lru_cache(maxsize=128)
def _file_hash(path,size,modified):
    return digest(Path(path).read_bytes())

def file_signature(path):
    path=Path(path);s=path.stat();return _file_hash(str(path.resolve()),s.st_size,s.st_mtime_ns)

def configuration(kind,settings=None):
    settings=settings or {}
    method={'text_embedding':'embeddings','image_embedding':'images','image_text':'image_text','reranker':'rerank','ocr':'ocr'}[kind]
    helpers=[encoded,tokenizer]+([normalized] if kind!='reranker' else []) if kind in ('text_embedding','image_text','reranker') else [normalized] if kind=='image_embedding' else []
    implementation=digest([inspect.getsource(getattr(LocalModels,method))]+[inspect.getsource(f) for f in helpers])
    specs={'text_embedding':('e5',['onnx/model_quantized.onnx','tokenizer.json','tokenizer_config.json']),
           'image_embedding':('clip',['onnx/vision_model_quantized.onnx']),
           'image_text':('clip',['onnx/text_model_quantized.onnx','tokenizer.json','tokenizer_config.json']),
           'reranker':('reranker',['onnx/model_quint8_avx2.onnx','tokenizer.json','tokenizer_config.json'])}
    if kind=='ocr':
        spec=importlib.util.find_spec('rapidocr_onnxruntime')
        if spec is None:raise ValueError('RapidOCR 运行环境缺失')
        base=Path(spec.origin).parent
        files={p.relative_to(base).as_posix():file_signature(p) for p in sorted(base.rglob('*')) if p.suffix.lower() in ('.onnx','.yaml','.yml')}
        return dict(processor='RapidOCR ONNX',files=files,parameters=dict(det_use_cuda=False,cls_use_cuda=False,rec_use_cuda=False),implementation=implementation,recipe='ocr-cpu-v2')
    model,files=specs[kind]
    params={'text_embedding':dict(max_tokens=settings.get('text_max_tokens',512),pooling='masked_mean',normalize=True,prefix='role: '),
            'image_embedding':dict(size=[224,224],resize='ImageOps.fit:BICUBIC',normalize=True,mean=[.48145466,.4578275,.40821073],std=[.26862954,.26130258,.27577711]),
            'image_text':dict(max_tokens=77,normalize=True),
            'reranker':dict(max_tokens=512,sigmoid_a=1,sigmoid_b=0)}[kind]
    return dict(processor=kind,files={f:file_signature(MODEL/model/f) for f in files},parameters=params,implementation=implementation,recipe='local-model-config-v2')

def write(path,value):
    path=Path(path);temporary=path.with_name(path.name+'.tmp-'+str(threading.get_ident()))
    raw_write(temporary,value);temporary.replace(path)


def session(name,filename):
    import onnxruntime as ort
    key=(name,filename,file_signature(MODEL/name/filename))
    with LOCK:
        if key not in SESSIONS:
            options=ort.SessionOptions();options.intra_op_num_threads=4;options.inter_op_num_threads=1
            SESSIONS[key]=ort.InferenceSession(str(MODEL/name/filename),sess_options=options,providers=['CPUExecutionProvider'])
        return SESSIONS[key]


def tokenizer(name,length):
    from tokenizers import Tokenizer
    key=(name,length,file_signature(MODEL/name/'tokenizer.json'),file_signature(MODEL/name/'tokenizer_config.json'))
    if key not in TOKENIZERS:
        t=Tokenizer.from_file(str(MODEL/name/'tokenizer.json'))
        cfg=read(MODEL/name/'tokenizer_config.json')
        pad=cfg.get('pad_token','[PAD]')
        if isinstance(pad,dict):pad=pad['content']
        t.enable_padding(pad_id=t.token_to_id(pad) or 0,pad_token=pad)
        t.enable_truncation(max_length=length)
        TOKENIZERS[key]=t
    return TOKENIZERS[key]


def encoded(name,texts,length=512):
    batch=tokenizer(name,length).encode_batch(texts)
    return dict(input_ids=np.array([x.ids for x in batch],dtype=np.int64),
                attention_mask=np.array([x.attention_mask for x in batch],dtype=np.int64),
                token_type_ids=np.array([x.type_ids for x in batch],dtype=np.int64))


def normalized(values):
    a=np.asarray(values,dtype=np.float32)
    return a/(np.linalg.norm(a,axis=-1,keepdims=True)+1e-12)


class LocalModels:
    def __init__(self,cache=CACHE,settings=None):
        self.cache=Path(cache);self.cache.mkdir(parents=True,exist_ok=True);self.settings=dict(settings or {});self.counters={}

    def configuration(self,kind):return configuration(kind,self.settings)

    def for_settings(self,settings):return LocalModels(self.cache,settings)

    def count(self,name,amount=1):self.counters[name]=self.counters.get(name,0)+amount

    def valid_vector(self,path,dimensions):
        if not path.exists():return None
        from .dependencies import vector
        try:value=read(path)
        except (ValueError,OSError):return None
        return value['vector'] if vector(value.get('vector'),dimensions) and (not value.get('output_hash') or value['output_hash']==digest(value['vector'])) else None

    def status(self):
        import importlib.util
        required={'e5':'onnx/model_quantized.onnx','reranker':'onnx/model_quint8_avx2.onnx','clip':'onnx/vision_model_quantized.onnx'}
        return dict({k:(MODEL/k/f).exists() for k,f in required.items()},ocr=importlib.util.find_spec('rapidocr_onnxruntime') is not None)

    def embeddings(self,texts,role='passage'):
        results={};missing=[];config=self.configuration('text_embedding')
        for text in dict.fromkeys(texts):
            key=digest([config,role,text]);path=self.cache/'text'/(key+'.json');cached=self.valid_vector(path,384)
            if cached is not None:results[text]=cached;self.count('text_cache_hits')
            else:missing.append((text,path))
        with LOCK:
            for start in range(0,len(missing),12):
                group=missing[start:start+12];inputs=encoded('e5',[role+': '+text for text,_ in group],config['parameters']['max_tokens'])
                model=session('e5','onnx/model_quantized.onnx');feed={i.name:inputs[i.name] for i in model.get_inputs()}
                outputs=model.run(None,feed)[0];mask=inputs['attention_mask'][...,None]
                vectors=normalized((outputs*mask).sum(axis=1)/np.maximum(mask.sum(axis=1),1))
                self.count('text_inferences',len(group))
                for (text,path),vector in zip(group,vectors):
                    results[text]=vector.tolist();write(path,dict(model='multilingual-e5-small',role=role,configuration=config,vector=vector.tolist(),input_hash=digest(text),output_hash=digest(vector.tolist())))
        return np.asarray([results[t] for t in texts],dtype=np.float32)

    def rerank(self,question,texts):
        result={};missing=[];config=self.configuration('reranker')
        for text in dict.fromkeys(texts):
            path=self.cache/'rerank'/(digest([config,question,text])+'.json')
            value=read(path).get('score') if path.exists() else None
            if isinstance(value,(float,int)) and np.isfinite(value) and 0<=value<=1:result[text]=value
            else:missing.append((text,path))
        with LOCK:
            for start in range(0,len(missing),8):
                group=missing[start:start+8];inputs=encoded('reranker',[(question,text) for text,_ in group])
                model=session('reranker','onnx/model_quint8_avx2.onnx');raw=model.run(None,{i.name:inputs[i.name] for i in model.get_inputs()})[0]
                values=1/(1+np.exp(-np.clip(raw.reshape(-1),-40,40)))
                for (text,path),value in zip(group,values):
                    result[text]=float(value);write(path,dict(model='mmarco-mMiniLMv2-L12-H384-v1',score=float(value),uncalibrated=True))
        return [result[t] for t in texts]

    def images(self,paths):
        result={};config=self.configuration('image_embedding')
        with LOCK:
            for filename in dict.fromkeys(map(str,paths)):
                p=Path(filename);key=digest([config,digest(p.read_bytes())]);cache=self.cache/'image'/(key+'.json');cached=self.valid_vector(cache,512)
                if cached is not None:result[filename]=cached;self.count('image_cache_hits');continue
                with Image.open(p) as image:
                    image=ImageOps.fit(image.convert('RGB'),(224,224),method=Image.Resampling.BICUBIC)
                    array=np.asarray(image,dtype=np.float32)/255
                array=(array-np.array([.48145466,.4578275,.40821073]))/np.array([.26862954,.26130258,.27577711])
                model=session('clip','onnx/vision_model_quantized.onnx')
                vector=normalized(model.run(None,{'pixel_values':array.transpose(2,0,1)[None].astype(np.float32)})[0])[0]
                self.count('image_inferences');result[filename]=vector.tolist();write(cache,dict(model='clip-vit-base-patch32',configuration=config,vector=vector.tolist(),file_hash=digest(p.read_bytes()),output_hash=digest(vector.tolist())))
        return np.array([result[str(p)] for p in paths],dtype=np.float32)

    def image_text(self,text):
        path=self.cache/'image_text'/(digest([self.configuration('image_text'),text])+'.json');cached=self.valid_vector(path,512)
        if cached is not None:return np.array(cached,dtype=np.float32)
        with LOCK:
            model=session('clip','onnx/text_model_quantized.onnx');inputs=encoded('clip',[text],77)
            raw=model.run(None,{i.name:inputs[i.name] for i in model.get_inputs()})[0]
            vector=normalized(raw)[0];write(path,dict(model='clip-vit-base-patch32',vector=vector.tolist()))
        return vector

    def ocr(self,path):
        config=self.configuration('ocr');cache=self.cache/'ocr'/(digest([config,digest(Path(path).read_bytes())])+'.json')
        if cache.exists():
            value=read(cache)
            if value.get('output_hash')==digest(value.get('lines')):self.count('ocr_cache_hits');return value
        from rapidocr_onnxruntime import RapidOCR
        with LOCK:
            key=('ocr',digest(config))
            if key not in SESSIONS:SESSIONS[key]=RapidOCR(det_use_cuda=False,cls_use_cuda=False,rec_use_cuda=False,intra_op_num_threads=4,inter_op_num_threads=1)
            rows,timing=SESSIONS[key](str(path))
        self.count('ocr_inferences')
        output=dict(engine='RapidOCR ONNX',configuration=config,lines=[dict(box=box,text=text,confidence=float(score)) for box,text,score in (rows or [])],timing=timing)
        output['output_hash']=digest(output['lines'])
        write(cache,output);return output
