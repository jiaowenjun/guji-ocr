#!/usr/bin/env python3
"""Portable YOLO26 frame training with an optional non-saturating corner loss."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import time


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def frame_keypoint_forward(self, pred, target, mask, area):
    """Smooth L1 in object-scale coordinates; distant corners retain gradients."""
    import torch.nn.functional as F
    scale=area.clamp_min(1).sqrt().unsqueeze(-1)
    distance=F.smooth_l1_loss(pred[...,:2]/scale,target[...,:2]/scale,
                            reduction='none',beta=.01).sum(-1)
    per_object=(distance*mask).sum(-1)/mask.sum(-1).clamp_min(1)
    return per_object.mean()


def install_worker_loss(trainer):
    """DDP workers must install the same loss before lazy criterion creation."""
    import torch
    from ultralytics.utils.loss import KeypointLoss
    torch.set_num_threads(4)
    KeypointLoss.forward = frame_keypoint_forward
    print('FRAME_WORKER_LOSS '+json.dumps({'rank':os.environ.get('LOCAL_RANK','-1'),
                                         'loss':'smooth_l1'}),flush=True)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--weights',type=Path,required=True)
    p.add_argument('--project',type=Path,required=True)
    p.add_argument('--name',required=True)
    p.add_argument('--epochs',type=int,default=60)
    p.add_argument('--batch',type=int,default=4)
    p.add_argument('--imgsz',type=int,default=960)
    p.add_argument('--device',default='0')
    p.add_argument('--workers',type=int,default=2)
    p.add_argument('--freeze',type=int,default=0)
    p.add_argument('--lr0',type=float,default=.0005)
    p.add_argument('--nbs',type=int,default=16)
    p.add_argument('--loss',choices=['smooth_l1','oks'],default='smooth_l1')
    p.add_argument('--augment',choices=['none','mild'],default='mild')
    p.add_argument('--save-period',type=int,default=10)
    p.add_argument('--log-dir',type=Path,required=True)
    args=p.parse_args()
    if (args.project/args.name).exists():raise ValueError('Run already exists; choose a new name.')
    args.log_dir.mkdir(parents=True,exist_ok=True)
    os.environ.setdefault('YOLO_CONFIG_DIR',str(args.project.parent/'ultralytics-settings'))
    import torch
    import ultralytics
    from ultralytics import YOLO
    from ultralytics.utils.loss import KeypointLoss
    torch.set_num_threads(4)
    if args.loss=='smooth_l1':KeypointLoss.forward=frame_keypoint_forward
    data=json.loads(args.data.read_text())
    data['path']=str(args.data.resolve().parent)
    data['kpt_oks_sigmas']=[.25]*4
    resolved=args.log_dir/f'{args.name}.data.yaml'
    resolved.write_text(json.dumps(data,indent=2)+'\n')
    cfg=dict(data=str(resolved.resolve()),device=args.device,imgsz=args.imgsz,batch=args.batch,
             nbs=args.nbs,epochs=args.epochs,patience=args.epochs,workers=args.workers,cache=False,
             amp=False,seed=20261127,deterministic=True,optimizer='AdamW',lr0=args.lr0,lrf=.1,
             weight_decay=.0005,warmup_epochs=2,freeze=args.freeze,rect=False,
             mosaic=0,mixup=0,copy_paste=0,cutmix=0,fliplr=0,flipud=0,
             degrees=1.5 if args.augment=='mild' else 0,
             translate=.025 if args.augment=='mild' else 0,
             scale=.06 if args.augment=='mild' else 0,shear=0,perspective=0,
             hsv_h=0,hsv_s=.1 if args.augment=='mild' else 0,hsv_v=.12 if args.augment=='mild' else 0,
             plots=False,save=True,save_period=args.save_period,project=str(args.project.resolve()),
             name=args.name,exist_ok=False,val=True,verbose=False,rle=0,nms=False)
    provenance={'python':platform.python_version(),'torch':torch.__version__,'cuda':torch.version.cuda,
                'ultralytics':ultralytics.__version__,'initial_weights':str(args.weights.resolve()),
                'weights_sha256':sha(args.weights),'data_sha256':sha(args.data),'trainer_sha256':sha(__file__),
                'loss':args.loss,'config':cfg,'hardware':[]}
    if torch.cuda.is_available():
        provenance['hardware']=[{'name':torch.cuda.get_device_name(i),
                                 'capability':torch.cuda.get_device_capability(i)} for i in range(torch.cuda.device_count())]
    (args.log_dir/f'{args.name}.provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    started=time.time();journal=args.log_dir/f'{args.name}.epochs.jsonl'
    def epoch_end(t):
        if int(os.environ.get('RANK','-1')) not in (-1,0):return
        if t.epoch>=args.epochs:return
        record={'epoch':t.epoch+1,'elapsed_s':round(time.time()-started,2),
                'metrics':{k:float(v) for k,v in t.metrics.items()},
                'train_losses':{k:float(v) for k,v in t.label_loss_items(t.tloss,prefix='train').items()},
                'cuda_max_memory_bytes':torch.cuda.max_memory_allocated() if torch.cuda.is_available() else None}
        with journal.open('a') as f:f.write(json.dumps(record)+'\n')
        print('FRAME_EPOCH '+json.dumps(record),flush=True)
    model=YOLO(str(args.weights));model.add_callback('on_fit_epoch_end',epoch_end)
    if args.loss=='smooth_l1':model.add_callback('on_train_start',install_worker_loss)
    model.train(**cfg)
    provenance.update(elapsed_s=time.time()-started,status='complete',run_dir=str(model.trainer.save_dir))
    (Path(model.trainer.save_dir)/'provenance.json').write_text(json.dumps(provenance,indent=2)+'\n')
    print('FRAME_TRAIN_COMPLETE '+str(model.trainer.save_dir),flush=True)


if __name__=='__main__':main()
