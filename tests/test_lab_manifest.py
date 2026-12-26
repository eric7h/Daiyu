import unittest
from scripts.lab.check_manifest import ID, check

XML='''<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="app.daiyu.android.lab">
<application android:debuggable="true" android:allowBackup="false">
<provider android:authorities="app.daiyu.android.lab.delivery"/>
<service android:name="app.daiyu.android.gui.GuiAccessibilityService" android:enabled="false"/>
<service android:name="app.daiyu.android.platform.CrossAppNotificationListener" android:enabled="false"/>
<activity-alias android:exported="true"><intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity-alias>
</application></manifest>'''

class LabManifest(unittest.TestCase):
    def test_accept_only_isolated_debug(self):
        self.assertEqual(ID,check(XML))

    def test_rejects_wrong_targets_and_shared_uid(self):
        for alt in ['app.daiyu.android','app.daiyu.android.synthetic','app.daiyu.android.lab.test']:
            with self.assertRaises(ValueError): check(XML.replace(ID,alt))
        with self.assertRaises(ValueError): check(XML.replace('package=', 'android:sharedUserId="shared" package='))

    def test_rejects_service_or_provider_leakage(self):
        for alt in [XML.replace('enabled="false"','enabled="true"',1),XML.replace('.lab.delivery','.delivery'),XML.replace('.lab.delivery','.lab.delivery;foreign')]:
            with self.assertRaises(ValueError): check(alt)

    def test_rejects_production_or_instrumentation(self):
        for alt in [XML.replace('debuggable="true"','debuggable="false"'),XML.replace('<application ','<instrumentation/><application '),XML.replace('LAUNCHER','DEFAULT')]:
            with self.assertRaises(ValueError): check(alt)

    def test_disabled_or_unexported_launcher_cannot_pass(self):
        for alt in [XML.replace('<activity-alias ', '<activity-alias android:enabled="false" '),
                    XML.replace('exported="true"', 'exported="false"'), XML.replace('action.MAIN','action.VIEW')]:
            with self.assertRaises(ValueError): check(alt)
