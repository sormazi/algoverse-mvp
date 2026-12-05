"""
Figures for the allocation simulation (docs/figures/allocation_sim_*.png).

Panel 1 reruns the simulation from allocation_sim.py with 2,000 runs per setting and adds a
fourth method: the cascade with its own random tasks per candidate (how the selection pilot
modeled it). Panel 2 shows the tie-break bug: "first draft" numbers come from the draft run in
which ties went to the first candidate (always the true best); "fixed" numbers are from
analysis/allocation_sim/results.md.

Usage (from the repo root): python3 docs/figures/make_allocation_figures.py
"""
import os, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
sys.path.insert(0, os.getcwd())
import allocation_sim as A

OUT = "docs/figures"
rng = np.random.default_rng(20261205); R = 2000
rows = []
for K,gap,sc,q in [(3,0.2,"spaced",0.0),(3,0.4,"spaced",0.0),(5,0.2,"spaced",0.0),(5,0.4,"spaced",0.0),(5,0.4,"rival",0.5)]:
    h=dict(own=0,shared=0,sysrs=0,all60=0)
    for _ in range(R):
        p,true=A.make_world(rng,K,gap,q,sc); best=int(true.argmax())
        train=rng.choice(A.POP,60,replace=False); search=train[:30]
        h['shared']+=A.pick_max(rng,[A.episodes(rng,p,v,search).mean() for v in range(K)])==best
        h['own']+=A.pick_max(rng,[A.episodes(rng,p,v,rng.choice(A.POP,30,replace=False)).mean() for v in range(K)])==best
        h['sysrs']+=A.sysrs(rng,p,K,train,30*K)==best
        h['all60']+=A.pick_max(rng,[A.episodes(rng,p,v,train).mean() for v in range(K)])==best
    r=dict(K=K,gap=gap,scenario=sc,**{k:v/R for k,v in h.items()}); rows.append(r); print(r, flush=True)

TXT="#191919"; SUB="#666666"; GRID="#e6e6e6"
C={"own":"#257de0","shared":"#f47230","sysrs":"#00b894","all60":"#f2a600"}
NAME={"own":"Cascade, own tasks per candidate (how my pilot modeled it)","shared":"Cascade, shared pinned tasks (how it actually runs)","sysrs":"SySRs, same budget","all60":"Every candidate on all 60 tasks (2x testing budget)"}
MK={"own":"o","shared":"s","sysrs":"D","all60":"^"}
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":TXT,"axes.labelcolor":SUB,"xtick.color":SUB,"ytick.color":TXT})
fig,ax=plt.subplots(figsize=(9,4.6),dpi=200)
lab=[]
for i,r in enumerate(rows):
    y=len(rows)-1-i
    vals=[r[k]*100 for k in C]; ax.plot([min(vals),max(vals)],[y,y],color=GRID,lw=2,zorder=1)
    for k in C:
        ax.scatter(r[k]*100,y,s=70,color=C[k],marker=MK[k],edgecolor="white",linewidth=1.5,zorder=3)
    lab.append(f"{r['K']} candidates, gap {r['gap']}"+("\n1 close rival + 3 weak" if r['scenario']=="rival" else ""))
    ax.text(r['sysrs']*100, y+0.25, f"{(r['sysrs']-r['shared'])*100:+.0f}", ha="center", fontsize=8, color=SUB)
ax.set_yticks(range(len(rows))[::-1]); ax.set_yticklabels(lab)
ax.set_xlabel("Runs where the method picked the truly best harness (%)")
ax.set_xlim(40,85); ax.set_ylim(-0.6,len(rows)-0.3); ax.grid(axis="x",color=GRID,lw=0.8); ax.set_axisbelow(True)
for s in ["top","right","left"]: ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color(GRID); ax.tick_params(axis="y",length=0)
h=[plt.Line2D([],[],marker=MK[k],color="w",markerfacecolor=C[k],markersize=8,label=NAME[k]) for k in C]
ax.legend(handles=h,loc="upper center",bbox_to_anchor=(0.45,-0.16),ncol=2,frameon=False,fontsize=8.5)
fig.suptitle("Sharing tasks is worth 1 to 9 points, and the cascade already does it",x=0.02,ha="left",fontsize=12,fontweight="bold")
ax.set_title("Small numbers over the green diamonds: SySRs minus the real cascade, in points. 2,000 simulated runs per row (about ±1.1 points each)",loc="left",fontsize=8.5,color=SUB)
fig.text(0.02,0.005,"Simulated: synthetic tasks with spread-out difficulty, coin-flip episodes. Not DTAP data. Script: sormazi/algoverse-mvp allocation_sim.py",fontsize=7.5,color=SUB)
fig.tight_layout(rect=(0,0.02,1,1)); fig.savefig(os.path.join(OUT, "allocation_sim_methods.png"),bbox_inches="tight",facecolor="white")

fig,axs=plt.subplots(1,2,figsize=(9,3.4),dpi=200,sharey=True)
S=["5 cand., gap 0.2","5 cand., gap 0.4","3 cand., gap 0.4"]
data={"First draft (ties went to the true best)":[(56,51),(75,73),(78,71)],"Fixed (random tie-breaks)":[(49,51),(72,74),(70,70)]}
for ax,(t,v) in zip(axs,data.items()):
    import numpy as np; x=np.arange(3); w=0.36
    b1=ax.bar(x-w/2-0.01,[a for a,_ in v],w,color=C["shared"],label="Cascade"); b2=ax.bar(x+w/2+0.01,[b for _,b in v],w,color=C["sysrs"],label="SySRs")
    for bars in (b1,b2):
        for r in bars: ax.text(r.get_x()+r.get_width()/2,r.get_height()+1,f"{r.get_height():.0f}",ha="center",fontsize=8,color=TXT)
    ax.set_title(t,loc="left",fontsize=10); ax.set_xticks(x); ax.set_xticklabels(S,fontsize=8.5); ax.set_ylim(0,90)
    for s in ["top","right","left"]: ax.spines[s].set_visible(False)
    ax.grid(axis="y",color=GRID,lw=0.8); ax.set_axisbelow(True); ax.tick_params(axis="y",length=0)
axs[0].set_ylabel("Picked the truly best (%)"); axs[1].legend(frameon=False,fontsize=8.5,loc="upper right")
fig.suptitle("A tie-break bug faked the cascade's lead; fixing it removed the lead",x=0.02,ha="left",fontsize=12,fontweight="bold")
fig.text(0.02,0.0,"Same simulation, 1,200 runs per setting. Lesson for the real replay: break ties at random.",fontsize=7.5,color=SUB)
fig.tight_layout(rect=(0,0.03,1,1)); fig.savefig(os.path.join(OUT, "allocation_sim_tiebreak.png"),bbox_inches="tight",facecolor="white")
