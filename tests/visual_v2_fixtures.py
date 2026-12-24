"""SYNTHETIC test data, images and records. Not provider calls or aesthetic approval.

A dossier is produced by the maintained functions (plan, pre-call dispatch,
registration, signed review). Its records therefore follow the current format,
instead of being a hand-written copy that goes stale when a gate changes.
"""
from __future__ import annotations
import base64,importlib.util,io,json,sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageOps,ImageChops,ImageFilter
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from preview_card import preview as render_preview
from twinlight_core.art_quality import sha256,snapshot,REVIEW_CHECKS
from twinlight_core.common import load,local_asset,safe_script_json
from twinlight_core.generation_plan import write_plan,register_image,bind_composite,bind_review
from twinlight_core.image_dispatch import dispatch
from twinlight_core.site import fill
from twinlight_core.visual_contract import review_checks

# Loaded by path: tests/quality repeats module names used in this folder, so it must not join sys.path.
_spec=importlib.util.spec_from_file_location('twinlight_quality_fixtures',ROOT/'tests/quality/quality_fixtures.py')
quality=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(quality)
PERSONA,design,host,sign,release_review=quality.PERSONA,quality.design,quality.host,quality.sign,quality.release_review
RUN='synthetic-run'
TOOL='SYNTHETIC-TEST-ADAPTER'

def save(p,d):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def ref(p,root=None):
    p=Path(p);return {'file':p.relative_to(root).as_posix() if root else p.name,'sha256':sha256(p)}

def images(root,size=(600,800)):
    root=Path(root);root.mkdir(parents=True,exist_ok=True);w,h=size
    bg=Image.new('RGBA',size,(24,38,58,255));d=ImageDraw.Draw(bg)
    for y in range(0,h,20):d.rectangle((0,y,w,y+8),fill=(50+y%90,65+y%60,84,255))
    sub=Image.new('RGBA',size);d=ImageDraw.Draw(sub);d.ellipse((w*.27,h*.22,w*.65,h*.69),fill=(180,124,95,255))
    d.rectangle((w*.4,h*.4,w*.75,h*.56),fill=(110,172,151,255))
    fx=Image.new('RGBA',size);ImageDraw.Draw(fx).ellipse((w*.7,h*.64,w*.78,h*.7),fill=(100,165,224,230))
    spirit=Image.new('RGBA',size);text=Image.new('RGBA',size);d=ImageDraw.Draw(text)
    d.rectangle((w*.18,h*.79,w*.82,h*.84),fill=(235,240,230,255))
    d.text((w*.2,h*.8),'SYNTHETIC TEST ONLY',fill=(12,22,32,255))
    alpha=sub.getchannel('A');line=ImageOps.invert(ImageChops.difference(alpha.filter(ImageFilter.MaxFilter(5)),alpha.filter(ImageFilter.MinFilter(5)))).convert('RGBA')
    ims=dict(background=bg,subject=sub,effects=fx,spirit=spirit,text=text,lineart=line)
    for r,im in ims.items():im.save(root/(r+'.png'))
    merged=bg.copy()
    for r in ('spirit','subject','effects'):merged=Image.alpha_composite(merged,ims[r])
    merged.save(root/'prototype.png');merged.save(root/'composite.png');Image.alpha_composite(merged,text).save(root/'front.png')
    m={'schema_version':'1.0','persona_digest':PERSONA,'art_status':'generated','reference_consent':False,
       'assets':{r:r+'.png' for r in ims},'depths':{'background':-.25,'subject':.4,'effects':.5,'text':0},
       'notes':'SYNTHETIC test pixels; no image tool or reviewer was involved.'}
    save(root/'layers.json',m);return m

def brief(persona,**scene):
    """One person's art-direction-2 text: the only drawing brief card-spec accepts."""
    d=design();d['persona_digest']=persona;d['scene'].update(scene);return json.dumps(d,ensure_ascii=False)

def uri(p):return 'data:image/png;base64,'+base64.b64encode(Path(p).read_bytes()).decode()

def renderer(root):
    """The maintained card renderer, filled with these exact layer bytes and depths."""
    root=Path(root);m=load(root/'layers.json')
    values={'CARD_LAYERS':safe_script_json({r:uri(local_asset(root,f)) for r,f in m['assets'].items()}),
            **{'DEPTH_'+k:str(m['depths'][r]) for r,k in (('background','BG'),('subject','SUBJECT'),('effects','EFFECTS'))}}
    return fill((ROOT/'assets/template/src/holo-card.js').read_text(encoding='utf-8'),values)

def minimal_embedded(root):
    root=Path(root);p={'persona_digest':PERSONA,'content_ready':True,'art_mode':'layered','art_status':'generated'}
    merged=Image.open(root/'front.png').convert('RGB');buf=io.BytesIO();merged.save(buf,format='JPEG',quality=92)
    flat='data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode()
    h='<!doctype html><script id="journeyData" type="application/json">'+json.dumps({'persona':p})+'</script>\n<script>\nconst CARD_PERSONA='+json.dumps(p)+';\n'+renderer(root)+'\nconst V9_CARD_IMAGE='+json.dumps(flat)+';\n</script>'
    (root/'embedded.html').write_text(h,encoding='utf-8');return root/'embedded.html'

def preview(root):
    root=Path(root);render_preview(root/'layers.json',root/'preview.html');return root/'preview.html'

def open_run(root,persona=PERSONA,**image):
    """Host facts and the attempt ledger of one run. Kept inside the card folder,
    so nothing is written outside the directory a test owns."""
    run=Path(root).resolve()/RUN;value=host();value['image'].update({'native_canvases':[[600,800],[300,400]],**image})
    save(run/'host.json',value);save(run/'run-state.json',{'mode':'card','persona_digest':persona,'stages':{}})
    return run

def capabilities(root):return load(Path(root)/RUN/'host.json')['image']

def plan(root,phase='prototype',canvas=(600,800)):
    return write_plan(Path(root)/'art-direction.json',Path(root),phase=phase,canvas=canvas,capabilities=capabilities(root))

def reserve(root,role):
    """Record the dispatch that must exist before an image call."""
    root=Path(root).resolve();run=root/RUN;folder=root/'dispatch'
    used=len(list(folder.iterdir())) if folder.is_dir() else 0
    out=folder/(role+'-'+str(used+1)+'.json');dispatch(root/'generation-plan.json',role,run,run/'host.json',out)
    return out

def return_image(root,role,image=None,ident=None,**options):
    """Reserve one call, then register its synthetic return."""
    root=Path(root).resolve();ident=ident or 'SYNTHETIC-ARTIFACT-'+role
    raw=root/'returns'/(ident+'.txt');raw.parent.mkdir(exist_ok=True);raw.write_text('SYNTHETIC TEST RESPONSE ONLY: '+ident)
    options={'dispatch_path':reserve(root,role),**options} if 'dispatch_path' not in options else options
    return register_image(root/'generation-plan.json',role,image or root/(role+'.png'),raw,
                          **{'tool':TOOL,'call_id':'TEST-'+ident,'artifact_id':ident,**options})

def recorded_call(root,role):
    """Path and content of the registered call that supplied this role."""
    root=Path(root);path=root/load(root/'art-evidence.json')['images'][role]['call']['file'];return path,load(path)

def change_call(root,role,change):
    """Edit one recorded call and rebind its hash, so only that edit can fail."""
    root=Path(root);path,call=recorded_call(root,role);change(call);save(path,call)
    e=load(root/'art-evidence.json');e['images'][role]['call']=ref(path,root);save(root/'art-evidence.json',e)

def shown(root,stage):
    return {'front':Path(root)/'front.png','preview':Path(root)/'preview.html'} if stage=='final' else {}

def approve(root,stage):
    """Sign and bind a synthetic observation of the current files."""
    root=Path(root).resolve();targets,_,d,_=snapshot(root/'layers.json',PERSONA,stage=stage,**shown(root,stage))
    capture=root/(stage+'-observations.txt');capture.write_text('SYNTHETIC REVIEW RECORD FOR UNIT TESTS ONLY. NOT REAL AESTHETIC APPROVAL.')
    r={'stage':stage,'targets':targets[stage],'observer':'SYNTHETIC TEST','observed_at':'2026-10-05T10:00:00Z','decision':'accept','blockers':[],
       'checks':{k:{'passed':True,'observation':'Synthetic test assertion for '+k} for k in review_checks(d,stage,REVIEW_CHECKS[stage])},'capture':ref(capture)}
    if stage=='final':
        for i,n in enumerate(('left','right','mobile')):
            im=Image.open(root/'prototype.png').convert('RGBA');im.putpixel((2,2),(20+i*70,20,80,255));im.save(root/(n+'.png'))
        r['views']={n:ref(root/(n+'.png')) for n in ('left','right','mobile')}
    path=root/(stage+'-review.json');save(path,sign(root,r,stage))
    return bind_review(root/'layers.json',path,**shown(root,stage))

def change_review(root,stage,change):
    """Edit one observation, then sign and bind it again, so only that edit can fail."""
    root=Path(root).resolve();path=root/(stage+'-review.json');r=load(path);change(r);save(path,sign(root,r,stage))
    e=load(root/'art-evidence.json');e['reviews'][stage]=ref(path);save(root/'art-evidence.json',e)
    return path

def reviewed_prototype(root,style='eastern-fantasy-scroll',size=(600,800)):
    root=Path(root).resolve();images(root,size);save(root/'art-direction.json',design(style=style));open_run(root)
    plan(root,canvas=size);return_image(root,'prototype');approve(root,'prototype')
    return root/'layers.json'

def review_card(root):
    root=Path(root);bind_composite(root/'layers.json',root/'composite.png');approve(root,'composite')
    preview(root);approve(root,'final')

def dossier(root,style='eastern-fantasy-scroll',size=(600,800)):
    layers=reviewed_prototype(root,style,size);root=layers.parent;plan(root,'layers')
    for role in ('background','subject','effects'):return_image(root,role)
    review_card(root);return layers
