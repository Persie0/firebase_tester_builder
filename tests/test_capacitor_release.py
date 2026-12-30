import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
import yaml

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'.github/scripts'))
import capacitor_release as release
import detect_android_project as detector

class CapacitorReleaseTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
    def make_gradle(self,text):
        p=self.root/'android/app/build.gradle';p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(text);return p
    def test_registered_apps_match_dispatch_and_packages(self):
        import json
        registry=ROOT/'capacitor/apps.json'
        apps=json.loads(registry.read_text())
        workflow=yaml.safe_load((ROOT/'.github/workflows/play_capacitor_auto.yml').read_text())
        inputs=workflow[True]['workflow_dispatch']['inputs']
        self.assertEqual(sorted(apps, key=str.casefold),inputs['app']['options'])
        self.assertEqual(inputs['play_track']['options'],['internal','internalsharing'])
        self.assertEqual(set(inputs),{'app','branch','publish_to_play','play_track','version_code','upload_artifact'})
        self.assertEqual(release.registered_app(registry,'biblestories')['project_dir'],'mobile')
        self.assertEqual(release.registered_app(registry,'signlanguage')['package'],'at.persie0.signlanguage')
        with self.assertRaises(ValueError): release.registered_app(registry,'../bad')
    def test_configure_existing_literal_and_missing_target(self):
        p=self.make_gradle('android {\n defaultConfig {\n applicationId "at.example.app"\n versionCode 1\n versionName "1.0"\n }\n}\n')
        (self.root/'android/variables.gradle').write_text('ext {\n targetSdkVersion = 37\n}\n')
        code,name=release.configure(self.root,'at.example.app','3')
        self.assertEqual(code,3);self.assertIn('targetSdkVersion 37',p.read_text())
        self.assertIn('versionCode 3',p.read_text());self.assertIn(f'versionName "{name}"',p.read_text())
        with self.assertRaises(ValueError):release.configure(self.root,'at.wrong.app')
        with self.assertRaises(ValueError):release.configure(self.root,'at.example.app','2')
    def test_preserve_existing_target_and_fail_ambiguous(self):
        p=self.make_gradle('android {\n defaultConfig {\n applicationId "at.example.app"\n targetSdkVersion rootProject.ext.targetSdkVersion\n versionCode 2\n versionName "1.0"\n }\n}\n')
        release.configure(self.root,'at.example.app')
        self.assertEqual(p.read_text().count('targetSdkVersion rootProject.ext.targetSdkVersion'),1)
        p.write_text(p.read_text()+'\nversionCode 9\n')
        with self.assertRaises(ValueError):release.configure(self.root,'at.example.app')
    def test_verify_actual_web_content_identity_and_native_abi(self):
        aab=self.root/'app.aab';xml=self.root/'manifest.xml'
        good='<manifest xmlns:android="http://schemas.android.com/apk/res/android" package="at.example.app" android:versionCode="3" android:versionName="1"><uses-sdk android:targetSdkVersion="37"/><application android:debuggable="false"/></manifest>'
        xml.write_text(good)
        with zipfile.ZipFile(aab,'w') as z:z.writestr('base/assets/public/index.html','<html/>')
        release.verify_bundle(aab,xml,'at.example.app',3,'1')
        with self.assertRaises(ValueError):release.verify_bundle(aab,xml,'at.wrong.app',3,'1')
        xml.write_text(good.replace('debuggable="false"','debuggable="true"'))
        with self.assertRaises(ValueError):release.verify_bundle(aab,xml,'at.example.app',3,'1')
        xml.write_text(good)
        with zipfile.ZipFile(aab,'a') as z:z.writestr('base/lib/x86/lib.so','binary')
        with self.assertRaises(ValueError):release.verify_bundle(aab,xml,'at.example.app',3,'1')
        with zipfile.ZipFile(aab,'a') as z:z.writestr('base/lib/arm64-v8a/lib.so','binary')
        release.verify_bundle(aab,xml,'at.example.app',3,'1')
        with zipfile.ZipFile(aab,'w') as z:z.writestr('base/manifest/AndroidManifest.xml','binary')
        with self.assertRaises(ValueError):release.verify_bundle(aab,xml,'at.example.app',3,'1')
    def test_generated_capacitor_with_lock_and_nested_detection(self):
        web=self.root/'mobile';web.mkdir()
        (web/'package.json').write_text('{"dependencies":{"@capacitor/core":"9","@capacitor/android":"9","@capacitor/cli":"9"}}')
        (web/'capacitor.config.json').write_text('{}')
        with self.assertRaises(ValueError):detector.detect(self.root,mode='debug')
        (web/'package-lock.json').write_text('{}')
        for path in ('','mobile','mobile/android'):
            result=detector.detect(self.root,path,mode='debug')
            self.assertEqual(result['type'],'capacitor');self.assertEqual(result['generated'],'true')
            self.assertEqual(result['root'],'mobile/android')
        with self.assertRaises(ValueError):detector.detect(self.root,'mobile',mode='auto')
    def test_release_gates_and_shared_publisher(self):
        w=yaml.safe_load((ROOT/'.github/workflows/play_capacitor_auto.yml').read_text())
        steps=w['jobs']['build']['steps'];names=[s.get('name') for s in steps]
        self.assertEqual(list(w[True]),['workflow_dispatch'])
        self.assertLess(names.index('Sign release AAB and verify upload certificate'),names.index('Verify AAB using pinned bundletool'))
        self.assertLess(names.index('Verify AAB using pinned bundletool'),names.index('Publish signed bundle to Play'))
        pub=next(s for s in steps if s.get('name')=='Publish signed bundle to Play')
        self.assertIn("env.SIGNING_ENABLED == 'true'",pub['if']);self.assertIn('publish_play.py',pub['run'])
        self.assertNotIn('production',str(w))

    def test_public_artifacts_and_play_are_opt_in(self):
        w=yaml.safe_load((ROOT/'.github/workflows/play_capacitor_auto.yml').read_text())
        inputs=w[True]['workflow_dispatch']['inputs']
        self.assertFalse(inputs['publish_to_play']['default'])
        self.assertFalse(inputs['upload_artifact']['default'])
        steps={s.get('name'):s for s in w['jobs']['build']['steps']}
        self.assertEqual(steps['Upload AAB artifact']['if'], 'inputs.upload_artifact')
        self.assertIn('inputs.publish_to_play || inputs.upload_artifact',steps['Checkout shared Kotlin signing identity']['if'])
        self.assertEqual(steps['Sign release AAB and verify upload certificate']['if'], 'inputs.publish_to_play || inputs.upload_artifact')
        self.assertIn('SIGNING_ENABLED=false',steps['Build unsigned release AAB']['run'])

    def test_little_bible_browser_installed_before_smoke(self):
        w=yaml.safe_load((ROOT/'.github/workflows/play_capacitor_auto.yml').read_text())
        steps={s.get('name'):s for s in w['jobs']['build']['steps']}
        run=steps['Install npm dependencies and build/sync Android assets']['run']
        self.assertRegex(run,r'biblestories\)\s+npx --no-install playwright install --with-deps chromium\s+npm test\s*;;')
