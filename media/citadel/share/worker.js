export default {
 async fetch(request, env) {
  const url = new URL(request.url)
  if (url.pathname !== '/Citadel.mp4') return env.ASSETS.fetch(request)
  if (!['HEAD','GET'].includes(request.method)) return new Response(null,{status:405})
  const file = await env.ASSETS.fetch(new URL('/Citadel.mp4',url).href)
  if(!file.ok) return file
  const h = new Headers(file.headers)
  h.set('Accept-Ranges','bytes')
  h.set('Content-Type','video/mp4')
  const range = request.headers.get('range')
  if(request.method==='HEAD') return new Response(null,{headers:h})
  if(!range) return new Response(file.body,{headers:h})
  const size = 7832136
  const m = /^bytes=(\d*)-(\d*)$/.exec(range)
  const start=m && m[1]? Number(m[1]):Math.max(0,size-Number(m?.[2]||0))
  const end=m && m[2] && m[1]? Math.min(size-1,Number(m[2])):size-1
  if(start>end || start>=size) return new Response(null,{status:416,headers:{'Content-Range':'bytes */'+size}})
  h.set('Content-Range','bytes '+start+'-'+end+'/'+size)
  h.set('Content-Length',String(end-start+1))
  if(start===0 && end===size-1)return new Response(file.body,{status:206,headers:h})
  return new Response((await file.arrayBuffer()).slice(start,end+1),{status:206,headers:h})
 }
}
