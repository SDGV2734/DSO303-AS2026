"""Isolated handler tests; mocked S3 calls are not emulator delivery evidence."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('notifier',Path(__file__).parent/'transcript-notifier/notifier.py')
notifier=importlib.util.module_from_spec(spec); spec.loader.exec_module(notifier)

class NotifierTests(unittest.TestCase):
    def event(self,key):
        return {'Records':[{'eventName':'ObjectCreated:Put','s3':{'bucket':{'name':'usms-student-data'},'object':{'key':key,'size':42}}}]}

    def execute(self,event,error=False):
        calls=[]
        def head_object(**kwargs):
            calls.append(kwargs)
            if error: raise ConnectionError('test endpoint unavailable')
        client=types.SimpleNamespace(head_object=head_object)
        modules={'boto3':types.SimpleNamespace(client=lambda *a,**kw:client),'botocore':types.ModuleType('botocore'),'botocore.config':types.SimpleNamespace(Config=lambda **kw:kw)}
        output=io.StringIO()
        with patch.dict(sys.modules,modules),contextlib.redirect_stdout(output):
            result=notifier.handler(event,None)
        return result,output.getvalue(),calls

    def test_url_decoding_and_readability(self):
        result,output,calls=self.execute(self.event('transcripts/stu+00417%2Bfinal.json'))
        self.assertEqual(result,{'processed':1,'keys':['transcripts/stu 00417+final.json']})
        self.assertEqual(calls[0]['Key'],'transcripts/stu 00417+final.json')
        self.assertIn('"readable": true',output)

    def test_non_transcript_never_calls_s3(self):
        result,output,calls=self.execute(self.event('notes/ignore-me.json'))
        self.assertEqual(result['processed'],0); self.assertEqual(calls,[])
        self.assertNotIn('USMS_NOTIFY ',output)

    def test_read_error_is_recorded_and_processing_continues(self):
        result,output,calls=self.execute(self.event('transcripts/missing.json'),error=True)
        self.assertEqual(result['processed'],1)
        self.assertIn('"read_error": "ConnectionError"',output)
        self.assertIn('"readable": false',output)

    def test_empty_and_multiple_records(self):
        self.assertEqual(self.execute({})[0],{'processed':0,'keys':[]})
        event=self.event('transcripts/a.json'); event['Records']+=self.event('transcripts/b.json')['Records']
        self.assertEqual(self.execute(event)[0]['processed'],2)

if __name__=='__main__': unittest.main(verbosity=2)
