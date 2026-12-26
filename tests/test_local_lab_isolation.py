from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

APP = Path(__file__).resolve().parents[1] / 'app'
A = '{http://schemas.android.com/apk/res/android}'

class LocalLabIsolationTest(unittest.TestCase):
    def test_lab_is_opt_in_and_debug_only(self):
        config = (APP/'build.gradle.kts').read_text()
        self.assertIn('providers.gradleProperty("daiyuLab")', config)
        self.assertIn('withBuildType("release")) { it.enable = false }', config)
        self.assertIn('check(!daiyuLab || !fixedSigning)', config)
        self.assertIn('check(!daiyuLab || !(daiyuSyntheticApplication', config)
        debug = config.split('        debug {')[1].split('        release {')[0]
        self.assertIn('if (daiyuLab) {\n                applicationIdSuffix = ".lab"', debug)
        self.assertEqual(config.count('applicationIdSuffix = ".lab"'), 1)
        self.assertIn('manifestPlaceholders["labAllowSystemServices"] = (!daiyuLab).toString()',debug)
        self.assertIn('if (daiyuLab) getByName("debug").res.srcDir("src/lab/res")',config)

    def test_lab_names_and_service_targets(self):
        for loc in ['values','values-zh']:
            tree = ET.parse(APP/'src/lab/res'/loc/'lab_names.xml')
            self.assertEqual(tree.find("string[@name='app_name']").text, '代鱼实验室')
        main = ET.parse(APP/'src/main/AndroidManifest.xml')
        self.assertFalse(main.getroot().get(A+'sharedUserId'))
        for provider in main.findall('application/provider'):
            self.assertTrue(provider.get(A+'authorities').startswith('${applicationId}.'))
        debug = ET.parse(APP/'src/debug/AndroidManifest.xml')
        disabled = {s.get(A+'name') for s in debug.findall('application/service') if s.get(A+'enabled')=='${labAllowSystemServices}'}
        self.assertEqual(disabled, {'app.daiyu.android.gui.GuiAccessibilityService', 'app.daiyu.android.platform.CrossAppNotificationListener'})

    def test_shared_virtual_screen_is_rejected_before_http(self):
        code = (APP/'src/main/kotlin/app/daiyu/android/virtualscreen/VirtualScreenMcp.kt').read_text()
        body = code.split('private fun exchange(')[1].split('Request.Builder().url(SCREEN_ENDPOINT)')[0]
        self.assertIn('BuildConfig.APPLICATION_ID == "app.daiyu.android.lab"', body)
        self.assertIn('throw ScreenDiagnostic(ScreenPhase.CONNECT, ScreenIssue.FORBIDDEN)', body)
