"""Cluster-preserving beta-binomial Rabi profile likelihood, observation only.

Public range and gates match the original fitter. All nuisance parameters,
including dispersion, are re-estimated at every amplitude in the profile.
No simulator parameters or search observations enter validation fits.
"""
from functools import lru_cache
import numpy as np
from scipy.optimize import minimize, minimize_scalar, brentq
from scipy.special import betaln, digamma, xlogy
from scipy.stats import chi2
from . import rabi_demo as d

VERSION = 'rabi-beta-binomial-profile-v1'
RHO_BOUNDS = (1e-6, .25)  # numerical binomial limit and public model domain
GRID_POINTS = 241


def collect_clusters(scans):
    """Validate using the shared contract, but NEVER pool independent clusters."""
    d.collect_counts(scans)
    rows = [(a,n,k) for scan in scans for a,n,k,valid in zip(
        scan['amplitudes'],scan['shots'],scan['excited_counts'],scan['valid_mask'],strict=True) if valid]
    if not rows:
        return np.array([]), np.array([],int), np.array([],int)
    a,n,k = np.asarray(rows).T
    return a, n.astype(int), k.astype(int)


def likelihood(levels, z, n, k):
    """Negative log likelihood (excluding combinatorial constants) + gradient.

    levels=(baseline, contrast/(1-baseline), log concentration).
    This parameterization enforces nonnegative contrast without clipping means.
    """
    b,h,logc = levels
    c=np.exp(logc); p=b+(1-b)*h*z
    ap=p*c; bp=(1-p)*c
    val=-np.sum(betaln(k+ap,n-k+bp)-betaln(ap,bp))
    da=digamma(k+ap)-digamma(ap)
    db=digamma(n-k+bp)-digamma(bp)
    dp=-c*(da-db)
    dc=-(p*da+(1-p)*db-digamma(n+c)+digamma(c))
    grad=np.array([np.dot(dp,1-h*z),np.dot(dp,(1-b)*z),c*dc.sum()])
    return float(val),grad


class RabiProfile:
    """Reusable likelihood profile; different confidence levels reuse no future data."""
    def __init__(self, scans, amplitude_range=(0.,1.)):
        self.a,self.n,self.k=collect_clusters(scans)
        self.unique=np.unique(self.a); self.amplitude_range=amplitude_range
        if len(self.unique)<4 or len(self.a)<5:
            raise ValueError('Need >=4 distinct amplitudes and >=5 independent clusters')
        bounds=[(1e-7,1-1e-7),(1e-7,1-1e-7),
                (np.log(1/RHO_BOUNDS[1]-1),np.log(1/RHO_BOUNDS[0]-1))]
        # Always use both dispersion starts. No true noise-level initialization.
        starts=([.05,.90,np.log(50.)],[.05,.90,np.log(10000.)])
        @lru_cache(None)
        def profile(a_pi):
            z=np.sin(np.pi*self.a/(2*a_pi))**2
            def objective(x):
                v,g=likelihood(x,z,self.n,self.k)
                return v/len(z),g/len(z)
            solutions=[]
            for start in starts:
                res=minimize(objective,start,jac=True,bounds=bounds,method='L-BFGS-B',
                             options={'ftol':1e-12,'gtol':2e-7,'maxiter':180,'maxls':30})
                if not res.success:
                    res=minimize(objective,res.x,jac=True,bounds=bounds,method='SLSQP',
                                 options={'ftol':1e-10,'maxiter':180})
                if res.success and np.isfinite(res.fun): solutions.append(res)
            if not solutions:
                raise RuntimeError('Beta-binomial nuisance optimization failed')
            best=min(solutions,key=lambda r:r.fun)
            return float(best.fun*len(z)),best.x
        self.profile=profile
        grid=np.sort(1/np.linspace(1/d.FIT_RANGE[1],1/d.FIT_RANGE[0],GRID_POINTS))
        vals=[profile(float(x))[0] for x in grid]
        refined=[]
        for i in range(1,len(grid)-1):
            if vals[i]<vals[i-1] and vals[i]<=vals[i+1]:
                opt=minimize_scalar(lambda x:profile(float(x))[0],method='bounded',
                    bounds=(grid[i-1],grid[i+1]),options={'xatol':1e-9})
                if not opt.success: raise RuntimeError('Amplitude optimization failed')
                refined.append(float(opt.x))
        self.xs=sorted(set(map(float,grid))|set(refined))
        self.best=min(self.xs,key=lambda x:profile(x)[0])
        self.minimum,self.levels=profile(self.best)

    def fit(self,confidence=.95):
        if not d.finite_number(confidence) or not 0<confidence<1:
            raise ValueError('confidence must be in (0,1)')
        threshold=chi2.ppf(confidence,1)/2
        def boundary(x): return self.profile(float(x))[0]-self.minimum-threshold
        intervals=[]; start=self.xs[0] if boundary(self.xs[0])<=0 else None
        for left,right in zip(self.xs,self.xs[1:]):
            fl,fr=boundary(left),boundary(right)
            if fl>0>=fr: start=float(brentq(boundary,left,right,xtol=1e-9))
            elif fl<=0<fr:
                intervals.append([start,float(brentq(boundary,left,right,xtol=1e-9))]);start=None
        if start is not None: intervals.append([start,self.xs[-1]])
        ci=[intervals[0][0],intervals[-1][1]]
        b,h,logc=self.levels; contrast=(1-b)*h; rho=1/(1+np.exp(logc))
        pred=d.probability(self.a,self.best,b,contrast)
        pearson=float(np.sum((self.k-self.n*pred)**2/(self.n*pred*(1-pred)*(1+(self.n-1)*rho))))
        # Approximate residual screen, NOT a calibrated omnibus test. Four fitted
        # parameters and few clusters make the chi-square reference imperfect.
        df=len(self.a)-4; gof=float(chi2.sf(pearson,df))
        noise_interior=rho<RHO_BOUNDS[1]*(1-1e-4)
        checks={
            'ci_bounded':ci[0]>d.FIT_RANGE[0]+1e-8 and ci[1]<d.FIT_RANGE[1]-1e-8,
            'ci_in_control_range':self.amplitude_range[0]<ci[0]<=self.best<=ci[1]<=self.amplitude_range[1],
            'ci_precise':(ci[1]-ci[0])/(2*self.best)<=.05,
            'branch_resolved':len(intervals)==1,
            'contrast':contrast>=.5,
            'coverage':self.unique[0]<=.1*self.best and self.unique[-1]>=1.9*self.best
                       and np.max(np.diff(self.unique))<=.25*self.best,
            # Bound-hit must also reach the existing validation controller's gate.
            'gof':gof>=.01 and noise_interior,
            'dispersion_in_range':noise_interior}
        checks={k:bool(v) for k,v in checks.items()}
        result={'analysis_version':VERSION,'fit_status':'accepted' if all(checks.values()) else 'unresolved',
            'a_pi_estimate':self.best,'baseline':float(b),'contrast':float(contrast),
            'rho_estimate':float(rho),'rho_bounds':list(RHO_BOUNDS),'rho_at_numerical_floor':bool(rho<1.01*RHO_BOUNDS[0]),
            'confidence_level':confidence,'confidence_interval':ci,'confidence_components':intervals,
            'ci_method':'profile_LR_chi2_joint_baseline_contrast_dispersion_approximation',
            'fit_range':list(d.FIT_RANGE),'frequency_grid_points':GRID_POINTS,
            'independent_clusters':len(self.a),'unique_amplitudes':len(self.unique),
            'pearson_statistic':pearson,'gof_p':gof,'gof_df':df,
            'gof_method':'cluster_Pearson_chi2_approximation_not_bootstrap',
            'checks':checks,'quality_gate':all(checks.values()),
            'reasons':[k for k,v in checks.items() if not v]}
        if confidence==.95: result.update(ci95=ci,ci95_components=intervals)
        return result


def fit_rabi(scans, amplitude_range=(0.,1.), confidence=.95):
    return RabiProfile(scans,amplitude_range).fit(confidence)
