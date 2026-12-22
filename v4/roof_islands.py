# roof_islands.py RUN LAYER PHASE: every new region of a layer that touches nothing below it, whole part (roof-lab results)
import sys,numpy as np,trimesh,collections
sys.path[:0]=['lib','.']
import scad_primitives as sp
n,lay,ph=sys.argv[1],float(sys.argv[2]),float(sys.argv[3]); m=trimesh.load(f'/home/chaule/projects/prints/roof-lab/results/{n}/roof.stl'); m.merge_vertices(); M=sp.to_manifold(m)
zs=np.arange(lay*ph+1e-4,m.bounds[1,2],lay); prev=None; out=[]
for z in zs:
    c=M.slice(z)
    if prev is not None:
        new=c-prev
        if new.area()>1e-6:
            for piece in c.decompose():
                if (piece^prev).area()<1e-7:
                    b=piece.bounds(); x,y=(b[0]+b[2])/2,(b[1]+b[3])/2; out.append((z,piece.area(),np.hypot(x,y),np.degrees(np.arctan2(y,x))%360))
    prev=c
g=collections.defaultdict(list)
for z,a,r,t in out: g[(round(z,1),round(r,1))].append((a,t))
print(n,f'layer {lay} phase {ph}:',len(out),'islands;',' | '.join(f'z{k[0]} r{k[1]}: {len(v)}x, max {max(a for a,_ in v):.4f} mm2, at {sorted(round(t) for _,t in v)[:8]}' for k,v in sorted(g.items())))
