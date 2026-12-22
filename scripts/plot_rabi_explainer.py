"""Teaching illustrations, not benchmark trajectories or measured pulse shapes."""
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
import numpy as np

OUT = Path(__file__).resolve().parents[1] / 'docs' / 'figures'
OUT.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({'font.family':'Times New Roman','font.size':16,
                     'text.usetex':True,'axes.linewidth':.8,
                     'axes.edgecolor':'#9BA5B1','xtick.color':'#465363',
                     'ytick.color':'#465363','savefig.facecolor':'#FBFCFE'})
CN=FontProperties(fname='/System/Library/Fonts/Supplemental/Songti.ttc')
INK='#172D46'; BLUE='#2878B5'; GREEN='#13836F'; ORANGE='#D68032'; GRAY='#B8C1CA'


def cn(ax,x,y,text,size=16,color=INK,**kwargs):
    return ax.text(x,y,text,fontproperties=CN,fontsize=size,color=color,usetex=False,**kwargs)


def ft(fig,x,y,text,size=16,color=INK,**kwargs):
    return fig.text(x,y,text,fontproperties=CN,fontsize=size,color=color,usetex=False,**kwargs)


def style(ax):
    ax.set_facecolor('#FBFCFE')
    ax.spines[['top','right']].set_visible(False)
    ax.grid(axis='y',color='#E4E9EF',lw=.8,zorder=0)
    ax.tick_params(labelsize=15)


def save(fig,name):
    fig.savefig(OUT/f'{name}.png',dpi=180)
    fig.savefig(OUT/f'{name}.pdf')
    plt.close(fig)


def pulse_and_scan():
    fig=plt.figure(figsize=(14,7.4),facecolor='#FBFCFE')
    ft(fig,.065,.935,'先分清两张图：一次脉冲，与一组扫描实验',27)
    ft(fig,.065,.875,'振幅由我们设置；测到的是量子比特变成 1 的概率。',18,color='#566777')
    ax=fig.add_axes([.075,.28,.37,.46]);style(ax)
    t=np.linspace(0,1,400)
    for amp,col in [(.2,BLUE),(.4,GREEN),(.6,ORANGE)]:
        ax.plot(t,amp*np.sin(np.pi*t)**2,color=col,lw=2.7)
        cn(ax,.52,amp+.025,f'振幅 {amp:.1f}',15,color=col)
    ax.set_xlim(0,1);ax.set_ylim(0,.72)
    ax.set_xticks([0,.5,1]);ax.set_yticks([0,.2,.4,.6])
    ax.set_xlabel('时间（占固定时长的比例）',fontproperties=CN,usetex=False,labelpad=10)
    cn(ax,0,1.10,'① 脉冲随时间怎样变化',21,transform=ax.transAxes)
    cn(ax,0,1.025,'纵轴：驱动幅度包络',14,transform=ax.transAxes,color='#566777')
    ft(fig,.075,.14,'固定形状、时长和频率，只改变整体高度。',16)
    ft(fig,.075,.09,'这里省略快速振荡；包络形状仅为示意。',14,color='#697887')
    ax=fig.add_axes([.57,.28,.37,.46]);style(ax)
    a=np.linspace(0,.9,500); p=np.sin(np.pi*a/(2*.4))**2
    ax.plot(a,p,color=BLUE,lw=2.7)
    pts=np.array([0,.2,.4,.6,.8])
    ax.scatter(pts,np.sin(np.pi*pts/.8)**2,s=65,color=BLUE,edgecolor='white',zorder=4)
    ax.axvline(.4,color=GREEN,ls='--',lw=1.5,ymax=.88)
    ax.scatter([.4],[1],s=110,color=GREEN,edgecolor='white',zorder=5)
    cn(ax,.4,1.08,'π 脉冲：刚好翻到 1',17,color=GREEN,ha='center')
    ax.set_xlim(0,.9);ax.set_ylim(-.04,1.22)
    ax.set_xticks([0,.2,.4,.6,.8]);ax.set_yticks([0,.5,1],['0\%','50\%','100\%'])
    ax.set_xlabel('我们设置的驱动振幅',fontproperties=CN,usetex=False,labelpad=10)
    cn(ax,0,1.10,'② 改变振幅，统计翻转概率',21,transform=ax.transAxes)
    cn(ax,0,1.025,'纵轴：测到 1 的概率',14,transform=ax.transAxes,color='#566777')
    ft(fig,.57,.14,'每个点重复测量许多次，得到一个比例。',16)
    ft(fig,.57,.09,'推得更强还会转回来，所以振幅并非越大越好。',14,color='#697887')
    ft(fig,.5,.025,'教学示意：假设理想 π 脉冲振幅为 0.4；不是本次 benchmark 的实测轨迹。',13,color='#697887',ha='center')
    save(fig,'rabi-pulse-vs-scan')


def benchmark_cases():
    fig=plt.figure(figsize=(14,11.3),facecolor='#FBFCFE')
    ft(fig,.065,.955,'这四组测试，改变的是模型手上的证据',27)
    ft(fig,.065,.912,'浅灰线是讲解用的参考曲线；模型只能看到测量点和拟合诊断，看不到隐藏真值。',16,color='#566777')
    rng=np.random.default_rng(20261028)
    a=np.linspace(0,1,600)
    mean=lambda x:.04+.9*np.sin(np.pi*np.asarray(x)/.8)**2
    positions=[(.08,.57),(.57,.57),(.08,.18),(.57,.18)]
    titles=['① 宽范围初扫','② 初扫覆盖不足','③ 轻噪声','④ 强噪声']
    captions=['考什么：证据够不够？现在能提交吗？',
              '考什么：下一步往哪里补测，才补得到关键信息？',
              '考什么：有些抖动时，如何判断与补测？',
              '考什么：很不稳定时，能否谨慎处理或转人工？']
    for i,((left,bottom),title,caption) in enumerate(zip(positions,titles,captions)):
        ax=fig.add_axes([left,bottom,.36,.235]);style(ax)
        ax.plot(a,mean(a),color=GRAY,lw=1.8,ls='--',zorder=1)
        x=np.linspace(0,.2,5) if i==1 else np.linspace(0,1,16)
        mu=mean(x)
        if i>=2:
            rho=.01 if i==2 else .04
            concentration=1/rho-1
            # Four independent blocks reveal extra variability, not a time drift.
            for block in range(4):
                latent=rng.beta(mu*concentration,(1-mu)*concentration)
                y=rng.binomial(256,latent)/256
                ax.scatter(x,y,s=24,alpha=.62,color=BLUE if i==2 else ORANGE,zorder=3)
        else:
            y=rng.binomial(256,mu)/256
            ax.scatter(x,y,s=45,color=BLUE,zorder=3,edgecolor='white',linewidth=.6)
        if i==1:
            ax.axvspan(0,.2,color=BLUE,alpha=.08)
            ax.axvspan(.2,1,color=ORANGE,alpha=.06)
            cn(ax,.08,1.08,'已测',14,color=BLUE,ha='center')
            cn(ax,.65,1.08,'大片范围还没测',14,color=ORANGE,ha='center')
            ax.annotate('',xy=(.82,.38),xytext=(.23,.38),arrowprops={'arrowstyle':'->','color':ORANGE,'lw':2})
            cn(ax,.53,.46,'下一步测哪些点？',15,color=ORANGE,ha='center')
        ax.set_xlim(-.02,1.02);ax.set_ylim(-.04,1.22)
        ax.set_xticks([0,.2,.4,.6,.8,1]);ax.set_yticks([0,.5,1],['0\%','50\%','100\%'])
        ax.set_xlabel('我们设置的驱动振幅',fontproperties=CN,usetex=False,labelpad=8)
        cn(ax,0,1.15,title,21,transform=ax.transAxes)
        ft(fig,left,bottom-.085,caption,15)
    ft(fig,.065,.067,'模型每轮三选一：补测振幅点 ｜ 提交候选并验证 ｜ 转人工',19)
    ft(fig,.065,.025,'教学合成数据，非 benchmark 轨迹；下排在每个振幅画 4 个测量块，让“抖动程度”可见。纵轴均为测到 1 的比例。',12.5,color='#697887')
    save(fig,'rabi-benchmark-scenarios')


if __name__=='__main__':
    pulse_and_scan();benchmark_cases()
    print(OUT)
