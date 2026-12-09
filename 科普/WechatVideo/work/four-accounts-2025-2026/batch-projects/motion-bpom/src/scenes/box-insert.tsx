import {makeScene2D, Rect, Txt} from '@motion-canvas/2d';
import {all, createRef, waitFor} from '@motion-canvas/core';
export default makeScene2D(function* (view) {
 const total=createRef<Rect>(); const subset=createRef<Rect>();
 view.add(<><Rect width={1080} height={1080} fill={'#edf1e8'}/><Txt y={-410} text={'印尼 BPOM 2024年通报'} fontFamily={'Microsoft YaHei'} fontSize={48} fill={'#173c36'}/><Txt y={-320} text={'10—11月 · 四地区'} fontFamily={'Microsoft YaHei'} fontSize={36} fill={'#395b51'}/><Rect ref={total} width={850} height={540} y={65} radius={28} fill={'#1f6456'} opacity={0}><Txt y={-190} text={'全部发现 235项'} fontFamily={'Microsoft YaHei'} fontSize={55} fontWeight={700} fill={'#ffffff'}/><Rect ref={subset} width={720} height={250} y={95} radius={22} fill={'#e5bd70'} opacity={0}><Txt y={-45} text={'其中含药物成分'} fontFamily={'Microsoft YaHei'} fontSize={38} fill={'#163b33'}/><Txt y={45} text={'208项 · 约45.9亿盾'} fontFamily={'Microsoft YaHei'} fontSize={47} fontWeight={700} fill={'#163b33'}/></Rect></Rect><Txt y={420} text={'估值为监管机构当时估算'} fontFamily={'Microsoft YaHei'} fontSize={32} fill={'#395b51'}/></>);
 yield* total().opacity(1,0.8); yield* waitFor(1.3); yield* subset().opacity(1,0.8); yield* waitFor(4.1);
});
