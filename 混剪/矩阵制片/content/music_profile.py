"""Relative within-library acoustic profiles; these are estimates, not mood probabilities."""
def build_profiles(analysis_rows,mood_rows):
 features={r['sha256']:r.get('full_track_features',{}) for r in analysis_rows if r.get('sha256')}
 moods={r['sha256']:r for r in mood_rows if r.get('sha256') in features and r.get('scores')}
 def percentile(sha,field,source):
  rows=moods if source=='mood' else features
  def val(row):
   d=row.get('scores',{}) if source=='mood' else row
   if field=='tonal_concentration':
    chroma=d.get('chroma_energy') or []
    return sum(sorted(chroma,reverse=True)[:3]) if len(chroma)==12 else None
   return d.get(field)
  values=[val(x) for x in rows.values() if isinstance(val(x),(int,float))];x=val(rows.get(sha,{}))
  return sum(v<=x for v in values)/len(values) if values and isinstance(x,(int,float)) else .5
 out={}
 for sha,mood in moods.items():
  ranks={k:percentile(sha,k,'mood') for k in ('calm','focused','active','tense')}
  ranks.update({k:percentile(sha,k,'feature') for k in ('bpm_estimate','spectral_centroid_hz','transients_per_second','dynamic_ratio_90_10','tonal_concentration')})
  speed=ranks['bpm_estimate'];bright=ranks['spectral_centroid_hz'];density=ranks['transients_per_second'];dynamic=ranks['dynamic_ratio_90_10'];tonal=ranks['tonal_concentration']
  scores={'舒缓稳静':2*ranks['calm']+.5*ranks['focused']-.8*speed-.4*density-.3*ranks['tense']+.1*tonal,
          '审慎专注':1.7*ranks['focused']+.5*ranks['calm']-.5*ranks['active']-.35*ranks['tense']-.25*dynamic,
          '明快活跃':1.8*ranks['active']+.5*speed+.3*density+.2*bright-.5*ranks['tense'],
          '紧张悬疑':1.8*ranks['tense']+.3*dynamic-.3*ranks['calm']}
  ranked=sorted(scores,key=scores.get,reverse=True)
  out[sha]={'label':ranked[0],'relative_scores':scores,'ranks':ranks,'evidence_strength':'相对接近' if scores[ranked[0]]-scores[ranked[1]]<.15 else '相对突出','margin':round(scores[ranked[0]]-scores[ranked[1]],3),'note':'同库分位比较，不能作为已验证情绪分类或概率'}
 return out
