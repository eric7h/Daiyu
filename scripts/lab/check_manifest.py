"""Check the final merged manifest, not just the source configuration."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
ID='app.daiyu.android.lab'
A='{http://schemas.android.com/apk/res/android}'
SERVICES={'app.daiyu.android.gui.GuiAccessibilityService','app.daiyu.android.platform.CrossAppNotificationListener'}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def check(xml):
    root=ET.fromstring(xml)
    require(root.get('package') == ID and A+'sharedUserId' not in root.attrib, 'wrong application identity')
    require(root.find('instrumentation') is None,'instrumentation forbidden')
    app=root.find('application')
    require(app is not None and app.get(A+'debuggable')=='true','expected Debug APK')
    require(app.get(A+'allowBackup')=='false','backup must be disabled')
    providers=app.findall('provider')
    require(bool(providers) and all(v.startswith(ID+'.') for p in providers for v in p.get(A+'authorities','').split(';')),'provider identity')
    services={s.get(A+'name'):s.get(A+'enabled','true') for s in app.findall('service')}
    require(all(services.get(k)=='false' for k in SERVICES),'system listeners enabled or missing')
    launchers = []
    for component in list(app.findall('activity-alias')) + list(app.findall('activity')):
        if component.get(A+'enabled','true') != 'true' or component.get(A+'exported') != 'true':
            continue
        for intent in component.findall('intent-filter'):
            if (any(a.get(A+'name')=='android.intent.action.MAIN' for a in intent.findall('action')) and
                    any(c.get(A+'name')=='android.intent.category.LAUNCHER' for c in intent.findall('category'))):
                launchers.append(component)
                break
    require(len(launchers)==1, 'expected one enabled launcher')
    return ID

if __name__ == '__main__':
    print(check(Path(sys.argv[1]).read_bytes()))
