"""Opt-in, read-only capture of matching reports over the local HA REST API.
Never writes to Home Assistant. The token is read from the terminal, not saved.
"""
import argparse,csv,datetime,getpass,json,math,sys,time,urllib.request,urllib.parse
from ipaddress import ip_address
from pathlib import Path
ENERGY={'Wh':1.,'kWh':1000.,'MWh':1e6}; APPARENT={'VA':1.,'kVA':1000.}


def capture_base(raw):
    url=urllib.parse.urlsplit(raw)
    if (url.scheme not in ('http','https') or not url.hostname or url.username is not None
            or url.password is not None or url.query or url.fragment):
        raise ValueError('invalid Home Assistant URL')
    port=url.port
    if url.scheme=='https':
        return url.geturl().rstrip('/')
    try:
        address=ip_address(url.hostname)
    except ValueError:
        raise ValueError('HTTPS required except for a literal loopback address') from None
    if not address.is_loopback or '%' in url.hostname:
        raise ValueError('HTTPS required except for a literal loopback address')
    authority=f'[{address}]' if address.version==6 else str(address)
    if port is not None:
        authority+=f':{port}'
    return urllib.parse.urlunsplit(('http',authority,url.path.rstrip('/'),'',''))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--url',required=True,help='Home Assistant HTTPS URL (HTTP only for a literal loopback address)')
    ap.add_argument('--energy',default='sensor.example_zlinky_east')
    ap.add_argument('--apparent',default='sensor.example_zlinky_sinsts')
    ap.add_argument('--minutes',type=float,default=60)
    ap.add_argument('--output',type=Path,default=Path('powerfusion_capture.csv'))
    args=ap.parse_args()
    if not 0<args.minutes<=1440: ap.error('minutes: 0 < minutes <= 1440')
    try:
        base=capture_base(args.url)
    except ValueError as err:
        ap.error(str(err))
    if args.output.exists(): ap.error('output already exists (choose a new path)')
    token=getpass.getpass('Jeton HA temporaire (ne sera pas enregistré) : ')
    if not token.strip(): ap.error('token required')
    # Reject redirects and ambient proxies so the token stays on the direct connection.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**kw): return None
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def fetch(entity,units):
        req=urllib.request.Request(base+'/api/states/'+urllib.parse.quote(entity,safe='._'),headers={'Authorization':'Bearer '+token,'Accept':'application/json'})
        with opener.open(req,timeout=5) as response: d=json.load(response)
        t=datetime.datetime.fromisoformat(d.get('last_reported') or d['last_updated']).timestamp()
        value=float(d['state'])*units[d['attributes']['unit_of_measurement']]
        if not math.isfinite(value) or value<0: raise ValueError('invalid measurement')
        return t,value
    stop=time.monotonic()+args.minutes*60;last=None;origin=None;e0=None;n=0;skips=0
    with args.output.open('x',newline='') as f:
        w=csv.writer(f);w.writerow(['timestamp','east_wh','sinsts_va']);f.flush()
        try:
            while time.monotonic()<stop:
                try:
                    a,e=fetch(args.energy,ENERGY);b,s=fetch(args.apparent,APPARENT)
                    now=time.time()
                    if abs(a-b)<=2.5 and -1<=now-a<=30 and -1<=now-b<=30 and (last is None or a>last[0] and b>last[1]):
                        t=(a+b)/2
                        if origin is None: origin=t;e0=e
                        # Use elapsed time and a shifted index; avoid exporting the meter's lifetime total.
                        if e<e0: raise ValueError('meter reset; start a new capture')
                        w.writerow([round(t-origin,3),round(e-e0,6),s]);f.flush();last=(a,b);n+=1
                except (OSError,ValueError,KeyError,TypeError) as err:
                    skips+=1
                    if skips<=3: print('Lecture indisponible :',type(err).__name__,file=sys.stderr)
                time.sleep(1)
        except KeyboardInterrupt: pass
    print(f'{n} paires enregistrées, {skips} erreurs de lecture — {args.output}')
    if n<12: print('Pas assez de points : vérifier les unités, les timestamps et la disponibilité.',file=sys.stderr);return 1
    return 0
if __name__=='__main__':raise SystemExit(main())
