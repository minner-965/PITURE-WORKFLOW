"""Feishu Bitable SDK adapter. Importing this module performs no SDK import or network access."""
import re, sys, uuid
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

class FeishuError(RuntimeError):
    def __init__(self,kind,code=None):
        self.kind,self.code=kind,code
        super().__init__({'auth':'飞书认证失败，请核对 App ID 和 App Secret',
                          'permission':'飞书应用缺少多维表格 API 权限，请在开放平台申请权限并发布应用版本',
                          'table_access':'应用在这张表没有访问权限，请添加为文档应用并给可管理权限',
                          'transient':'飞书网络或服务暂不可用，将等待重试',
                          'not_found':'未找到该表或记录，请核对链接与应用的文档权限',
                          'invalid':'飞书链接或请求参数无效，请填写含数据表 ID 的 Base 链接',
                          'conflict':'同名字段类型不兼容，原字段已保留，请核对表格',
                          'other':'飞书操作失败，请核对安装组件或应用状态'}[kind])

def parse_table_url(url):
    try:
        p=urlsplit(url);host=(p.hostname or '').lower();q=parse_qs(p.query)
        if p.scheme!='https' or p.username or p.password or not (host=='feishu.cn' or host.endswith('.feishu.cn') or host=='larksuite.com' or host.endswith('.larksuite.com')): raise ValueError()
        m=re.fullmatch(r'/base/([A-Za-z0-9]+)',p.path.rstrip('/'))
        table=q.get('table',[])
        if not m or len(table)!=1 or not re.fullmatch(r'tbl[A-Za-z0-9]+',table[0]): raise ValueError()
        return m.group(1),table[0]
    except (ValueError,TypeError): raise FeishuError('invalid') from None

def _plain(x):
    if isinstance(x,(str,int,float,bool,type(None))):return x
    if isinstance(x,dict):return {k:_plain(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)):return [_plain(v) for v in x]
    if hasattr(x,'__dict__'):return {k:_plain(v) for k,v in vars(x).items() if not k.startswith('_') and v is not None}
    return str(x)


def _record(record):
    # Text fields can also be returned as an array of rich-text segments.
    fields = record.get('fields') or {}
    for name in ('标题','口播正文','审核意见'):
        value = fields.get(name)
        if isinstance(value,list) and all(isinstance(part,dict) and isinstance(part.get('text'),str) for part in value):
            fields[name] = ''.join(part['text'] for part in value)
    return record

def _error(code):
    if code in (401,10003,10014,10015,99991661,99991663,99991668):return 'auth'
    if code in (99991672,99991673):return 'permission'
    if code in (403,91403,1254302):return 'table_access'
    if code in (429,500,502,503,504,99991400,99991401,99991403,1254290):return 'transient'
    if code in (404,1254040,1254041,1254042,1254043,1254044):return 'not_found'
    if code in (409,1254060):return 'conflict'
    if code in (400,1254000):return 'invalid'
    return 'other'

class FeishuAdapter:
    def __init__(self, app_id, app_secret, *, sdk=None, client=None):
        if not app_id or not app_secret:raise FeishuError('auth')
        if sdk is None:
            vendor=Path(__file__).resolve().parent/'vendor'/'feishu-python'
            if vendor.is_dir() and str(vendor) not in sys.path:sys.path.insert(0,str(vendor))
            try:
                import lark_oapi as lark
                import lark_oapi.api.bitable.v1 as sdk
                from lark_oapi.core.log import logger
            except ImportError:raise FeishuError('other') from None
            # Keep SDK diagnostics off the stdout JSON protocol and never log token requests.
            logger.disabled = True
            client=client or lark.Client.builder().app_id(app_id).app_secret(app_secret).build()
        self.sdk=sdk;self.client=client;self._app_id=app_id;self._app_secret=app_secret
        if client is None:raise FeishuError('invalid')
    def _call(self,resource,action,request):
        return self._invoke(getattr(getattr(self.client.bitable.v1,resource),action),request)
    @staticmethod
    def _invoke(call,request):
        try:r=call(request)
        except (OSError,TimeoutError,ConnectionError):raise FeishuError('transient') from None
        except Exception as exc:
            name=type(exc).__name__.lower()
            if any(word in name for word in ('timeout','connection','network')):raise FeishuError('transient') from None
            if name in ('noauthorizationexception','obtainaccesstokenexception','accesstokenexception'):
                code=getattr(exc,'code',None)
                kind=_error(code)
                raise FeishuError('auth' if kind=='other' else kind,code) from None
            raise FeishuError('other') from None
        if not r.success():
            code=getattr(r,'code',None);raise FeishuError(_error(code),code)
        return r.data
    def _pages(self,token,table,resource,request_name,automatic=False):
        result=[];cursor=None;seen=set()
        while True:
            b=getattr(self.sdk,request_name).builder().app_token(token).table_id(table).page_size(100)
            if automatic:b=b.automatic_fields(True)
            if cursor:b=b.page_token(cursor)
            data=self._call(resource,'list',b.build())
            if data is None:raise FeishuError('other')
            result.extend(_plain(x) for x in (data.items or []))
            if not data.has_more:return result
            cursor=data.page_token
            if not cursor or cursor in seen:raise FeishuError('other')
            seen.add(cursor)
    def resolve_person(self, name, open_id=''):
        """Resolve a unique exact name within the app's authorized address book."""
        from lark_oapi.api.contact.v3 import ChildrenDepartmentRequest, FindByDepartmentUserRequest, GetUserRequest
        contact = self.client.contact.v3
        name=str(name or '').strip(); open_id=str(open_id or '').strip()
        if not name or (open_id and not re.fullmatch(r'ou_[A-Za-z0-9_-]+',open_id)): raise ValueError('请填写投稿人姓名及有效 Open ID')
        if open_id:
            req=GetUserRequest.builder().user_id(open_id).user_id_type('open_id').build()
            user=_plain(self._invoke(contact.user.get,req).user)
            if user.get('name')!=name or user.get('open_id')!=open_id or (user.get('status') or {}).get('is_exited'):
                raise ValueError('投稿人姓名与飞书 Open ID 不一致或账号已离职')
            return {'name':name,'open_id':open_id}
        def pages(call, make_request):
            cursor=''; seen=set()
            while True:
                builder=make_request().page_size(50)
                if cursor: builder=builder.page_token(cursor)
                data=self._invoke(call,builder.build())
                for item in data.items or []: yield _plain(item)
                if not data.has_more: return
                cursor=data.page_token
                if not cursor or cursor in seen: raise FeishuError('other')
                seen.add(cursor)
        departments=pages(contact.department.children,lambda: ChildrenDepartmentRequest.builder().department_id('0')
                          .department_id_type('open_department_id').fetch_child(True))
        depts=['0']+[d['open_department_id'] for d in departments if d.get('open_department_id')]
        matches={}
        for department in dict.fromkeys(depts):
            for user in pages(contact.user.find_by_department,lambda: FindByDepartmentUserRequest.builder().department_id(department)
                              .department_id_type('open_department_id').user_id_type('open_id')):
                if user.get('name')==name and user.get('open_id') and not (user.get('status') or {}).get('is_exited'):
                    matches[user['open_id']]=user
        if len(matches)!=1: raise ValueError('通讯录中未找到唯一同名人员，请填写该人员 Open ID 并核对应用通讯录范围')
        return {'name':name,'open_id':next(iter(matches))}

    def list_fields(self,token,table_id):return self._pages(token,table_id,'app_table_field','ListAppTableFieldRequest')
    def ensure_fields(self,token,table_id,fields):
        current=self.list_fields(token,table_id);existing={x['field_name']:x for x in current}
        for field in fields:
            name=field['field_name'];typ=field['type']
            if name in existing:
                if existing[name].get('type') not in field.get('compatible_types',(typ,)):
                    raise FeishuError('conflict')
                if existing[name].get('type')==3 and field.get('options'):
                    current_field=existing[name]
                    prop=current_field.get('property') or {}
                    options=prop.get('options')
                    if not isinstance(options,list) or any(not isinstance(o,dict) or not o.get('name') or not o.get('id') for o in options):
                        raise FeishuError('conflict')
                    present={option['name'] for option in options}
                    missing=set(field['options'])-present
                    if missing:
                        # Preserve the existing field and every option; only this
                        # explicitly authorized status addition can be patched.
                        if name!='审核状态' or missing!={'放弃'} or not current_field.get('field_id'):
                            raise FeishuError('conflict')
                        if set(prop)-set(self.sdk.AppTableFieldProperty._types) or any(set(o)-set(self.sdk.AppTableFieldPropertyOption._types) for o in options):
                            raise FeishuError('conflict')
                        amended={**prop,'options':[dict(o) for o in options]+[{'name':'放弃'}]}
                        body=self.sdk.AppTableField.builder().field_name(name).type(3).property(self.sdk.AppTableFieldProperty(amended)).build()
                        req=self.sdk.UpdateAppTableFieldRequest.builder().app_token(token).table_id(table_id).field_id(current_field['field_id']).request_body(body).build()
                        result=self._call('app_table_field','update',req)
                        if result is None or not getattr(result,'field',None):raise FeishuError('other')
                        existing[name]=_plain(result.field)
                continue
            builder=self.sdk.AppTableField.builder().field_name(name).type(typ)
            if field.get('options'):
                options=[self.sdk.AppTableFieldPropertyOption.builder().name(option).build() for option in field['options']]
                builder=builder.property(self.sdk.AppTableFieldProperty.builder().options(options).build())
            body=builder.build()
            req=self.sdk.CreateAppTableFieldRequest.builder().app_token(token).table_id(table_id).request_body(body).build()
            data=self._call('app_table_field','create',req);existing[name]=_plain(data.field)
        return list(existing.values())
    def list_records(self,token,table_id):
        return [_record(item) for item in self._pages(token,table_id,'app_table_record','ListAppTableRecordRequest',True)]
    def probe_record_access(self,token,table_id):
        request=self.sdk.ListAppTableRecordRequest.builder().app_token(token).table_id(table_id).page_size(1).build()
        return bool(self._call('app_table_record','list',request).items)
    def get_record(self,token,table_id,record_id):
        req=self.sdk.GetAppTableRecordRequest.builder().app_token(token).table_id(table_id).record_id(record_id).automatic_fields(True).build()
        return _record(_plain(self._call('app_table_record','get',req).record))
    def delete_record(self,token,table_id,record_id):
        if not isinstance(record_id,str) or not re.fullmatch(r'rec[A-Za-z0-9]+',record_id):raise FeishuError('invalid')
        req=self.sdk.DeleteAppTableRecordRequest.builder().app_token(token).table_id(table_id).record_id(record_id).build()
        return _plain(self._call('app_table_record','delete',req))
    def create_record(self,token,table_id,fields,client_token):
        try:
            if uuid.UUID(client_token).version!=4:raise ValueError()
        except (ValueError,TypeError,AttributeError):raise FeishuError('invalid') from None
        body=self.sdk.AppTableRecord.builder().fields(fields).build()
        req=self.sdk.CreateAppTableRecordRequest.builder().app_token(token).table_id(table_id).client_token(client_token).request_body(body).build()
        return _plain(self._call('app_table_record','create',req).record)
    def update_record(self,token,table_id,record_id,fields):
        body=self.sdk.AppTableRecord.builder().fields(fields).build()
        req=self.sdk.UpdateAppTableRecordRequest.builder().app_token(token).table_id(table_id).record_id(record_id).request_body(body).build()
        return _plain(self._call('app_table_record','update',req).record)
