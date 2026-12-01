#!/bin/bash
# Keep the Fab volume crawler alive across shell/process-group teardown.
# `nohup` alone is not enough here: the launcher's process group gets killed,
# taking the child with it. We (re)launch in a tight loop and log every exit
# with its status, so a silent stop becomes a diagnosable one.
set -u
cd "$(dirname "$0")/.."
OUT="assets/09-fab/volume"
LOG="/tmp/fab_supervisor.log"
PY=/tmp/venv3d/bin/python

TERMS="sword,chair,car,tree,rock,gun,robot,house,cat,dog,character,furniture,weapon,helmet,plant,skull,crate,barrel,building,table,lamp,door,window,book,bottle,food,shoe,hat,armor,shield,bow,axe,monster,creature,dragon,horse,fish,insect,flower,mushroom,crystal,potion,chest,key,coin,vase,plate,cup,knife,tool,gear,engine,pipe,pump,motor,drone,tank,plane,boat,bike,cart,statue,head,hand,body,hair,eye,tail,wing,claw,horn,bone,spine,feather,leaf,bark,log,brick,tile,carpet,curtain,pillow,blanket,sofa,bench,stool,shelf,cabinet,street,sign,gate,fence,stairs,bridge,tower,castle,ruin,forest,cave,mountain,island,ship,cannon,arrow,bag,ring,crown,mask,glove,boot,cloak,banner,map,scroll,lantern,torch,candle,fire,water,ice,snow,sand,grass,wood,metal,stone,glass,cloth,rope,chain,wheel,hammer,anvil,forge,cauldron,keg,basket,bowl,clock,radio,phone,computer,monitor,keyboard,screen,antenna,cable,lever,scope,lens,battery,generator,turbine,chip,panel,frame,pillar,arch,dome,ceiling,floor,wall,roof,path,road,rail,dock,crane,propeller,anchor,sail,mast,cabin,tent,pot,pan,mug,flask,seed,fern,vine,root,shell,egg,nest,button,dial,switch,fuse,flash,vault,shutter,hedge,track,pier,hook,pulley,winch,rotor,paddle,oar,rudder,hull,deck,firepit,grill,kettle,gourd,sapling,bulb,petal,husk,pearl,tusk,fang,hoof,mane,fin,scale,plume,crest,beak,burrow,hive,web,cocoon"

START_TS=$(date +%s)
while :; do
  echo "=== $(date '+%F %T') launching crawler" >> "$LOG"
  "$PY" tools/fab_volume.py --out "$OUT" \
      --max 4000 --max-bytes 200000000000 --cap-per-file 150000000 \
      --pages 12 --terms "$TERMS" >> "$LOG" 2>&1 < /dev/null
  rc=$?
  n=$("$PY" -c "import json;print(len(json.load(open('$OUT/manifest.json'))))" 2>/dev/null || echo 0)
  echo "=== $(date '+%F %T') exit rc=$rc files=$n" >> "$LOG"
  # Done when the crawler reports it exhausted every term with no new files.
  if [ "$rc" -eq 0 ] && [ "$n" -ge 3999 ]; then break; fi
  if [ $(( $(date +%s) - START_TS )) -gt 43200 ]; then
    echo "=== 12h ceiling reached" >> "$LOG"; break
  fi
  sleep 2
done
