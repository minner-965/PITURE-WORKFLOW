import sys,unittest,uuid,subprocess
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).parent/'vendor'/'feishu-python'))
import lark_oapi.api.bitable.v1 as sdk
import feishu_adapter as f

def response(data,code=0):return NS(success=lambda:code==0,code=code,data=data)
class Tests(unittest.TestCase):
 def setUp(self):
  self.fields=Mock();self.records=Mock();client=NS(bitable=NS(v1=NS(app_table_field=self.fields,app_table_record=self.records)))
  self.a=f.FeishuAdapter('id','secret',sdk=sdk,client=client)
 def test_module_import_is_lazy(self):
  result=subprocess.run([sys.executable,'-c',"import sys; import feishu_adapter; assert 'lark_oapi' not in sys.modules"],capture_output=True,text=True)
  self.assertEqual(result.returncode,0,result.stderr)
 def test_network_exception_is_waitable(self):
  self.records.list.side_effect=ConnectionError('sensitive details')
  with self.assertRaises(f.FeishuError) as e:self.a.list_records('base','tbl')
  self.assertEqual(e.exception.kind,'transient');self.assertNotIn('sensitive',str(e.exception))
 def test_url(self):
  self.assertEqual(f.parse_table_url('https://acme.feishu.cn/base/Abc123?table=tblXYZ'),('Abc123','tblXYZ'))
  for u in ('https://evilfeishu.cn/base/abc?table=tblx','https://acme.feishu.cn/wiki/abc?table=tblx','http://feishu.cn/base/abc?table=tblx'):
   with self.assertRaises(f.FeishuError):f.parse_table_url(u)
 def test_pagination_preserves_metadata(self):
  self.records.list.side_effect=[response(NS(items=[NS(record_id='r1',fields={'A':'x'},last_modified_by=NS(id='u'),last_modified_time=123)],has_more=True,page_token='next')),response(NS(items=[NS(record_id='r2',fields={},last_modified_by=None,last_modified_time=456)],has_more=False,page_token=None))]
  r=self.a.list_records('base','tbl');self.assertEqual([x['record_id'] for x in r],['r1','r2']);self.assertEqual(r[0]['last_modified_by'],{'id':'u'});self.assertEqual(r[1]['last_modified_time'],456)
  self.assertTrue(self.records.list.call_args_list[0].args[0].automatic_fields)
 def test_schema_only_adds_missing(self):
  self.fields.list.return_value=response(NS(items=[NS(field_name='保留',type=1)],has_more=False,page_token=None));self.fields.create.return_value=response(NS(field=NS(field_name='新增',type=1)))
  self.a.ensure_fields('base','tbl',[{'field_name':'保留','type':1},{'field_name':'新增','type':1}]);self.assertEqual(self.fields.create.call_count,1)
  with self.assertRaises(f.FeishuError) as e:self.a.ensure_fields('base','tbl',[{'field_name':'保留','type':2}])
  self.assertEqual(e.exception.kind,'conflict')
 def test_status_append_preserves_select_options(self):
  old=[NS(name='待审',id='optOne',color=4),NS(name='通过',id='optTwo',color=7),NS(name='已有其他',id='optThree',color=0)]
  self.fields.list.return_value=response(NS(items=[NS(field_name='审核状态',field_id='fldOne',type=3,property=NS(options=old))],has_more=False,page_token=None))
  self.fields.update.return_value=response(NS(field=NS(field_name='审核状态',field_id='fldOne',type=3)))
  spec={'field_name':'审核状态','type':3,'options':['待审','通过','放弃']}
  self.a.ensure_fields('base','tbl',[spec])
  req=self.fields.update.call_args.args[0];self.assertEqual(req.field_id,'fldOne')
  values=[f._plain(x) for x in req.request_body.property.options]
  self.assertEqual(values,[{'name':'待审','id':'optOne','color':4},{'name':'通过','id':'optTwo','color':7},{'name':'已有其他','id':'optThree','color':0},{'name':'放弃'}])
  self.fields.create.assert_not_called()
 def test_status_text_is_left_alone(self):
  self.fields.list.return_value=response(NS(items=[NS(field_name='审核状态',field_id='fldOne',type=1)],has_more=False,page_token=None))
  self.a.ensure_fields('base','tbl',[{'field_name':'审核状态','type':3,'compatible_types':(1,3),'options':['待审','放弃']}])
  self.fields.update.assert_not_called();self.fields.create.assert_not_called()
 def test_select_other_missing_option_fails_closed(self):
  self.fields.list.return_value=response(NS(items=[NS(field_name='审核状态',field_id='fldOne',type=3,property=NS(options=[NS(name='待审',id='optOne',color=1)]))],has_more=False,page_token=None))
  with self.assertRaises(f.FeishuError):self.a.ensure_fields('base','tbl',[{'field_name':'审核状态','type':3,'options':['待审','通过','放弃']}])
  self.fields.update.assert_not_called()
 def test_get_and_delete_records(self):
  self.records.get.return_value=response(NS(record=NS(record_id='r',fields={'A':'x'})))
  self.assertEqual(self.a.get_record('base','tbl','r')['record_id'],'r')
  self.records.delete.return_value=response(NS(deleted=True,record_id='recABC'))
  self.assertTrue(self.a.delete_record('base','tbl','recABC')['deleted'])
  req=self.records.delete.call_args.args[0]
  self.assertEqual(req.record_id,'recABC');self.assertEqual(req.http_method.name,'DELETE')
  for bad in ('','*','recABC,recXYZ','../../recABC',None):
   with self.assertRaises(f.FeishuError): self.a.delete_record('base','tbl',bad)
  self.assertEqual(self.records.delete.call_count,1)
 def test_record_create_token_and_error(self):
  self.records.create.return_value=response(NS(record=NS(record_id='r',fields={'A':'x'})));key=str(uuid.uuid4())
  self.assertEqual(self.a.create_record('base','tbl',{'A':'x'},key)['record_id'],'r');self.assertEqual(self.records.create.call_args.args[0].client_token,key)
  self.records.update.return_value=response(None,99991663)
  with self.assertRaises(f.FeishuError) as e:self.a.update_record('base','tbl','r',{})
  self.assertEqual(e.exception.kind,'auth');self.assertNotIn('secret',str(e.exception))
if __name__=='__main__':unittest.main()

