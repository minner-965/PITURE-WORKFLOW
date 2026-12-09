import {makeScene2D, Rect, Circle, Txt} from '@motion-canvas/2d';
import {all, createRef, waitFor} from '@motion-canvas/core';
export default makeScene2D(function* (view) {
 const a=createRef<Rect>(); const b=createRef<Rect>(); const c=createRef<Rect>();
 view.add(<><Rect width={1080} height={1080} fill={'#edf0f4'}/><Txt y={-440} text={'作者的入门准备观点'} fontFamily={'Microsoft YaHei'} fontSize={50} fill={'#243850'}/><Circle x={-330} y={-50} size={160} fill={'#456d88'}/><Circle x={-330} y={-92} size={52} fill={'#f4e4cf'}/><Rect x={-330} y={-18} width={100} height={58} radius={30} fill={'#f4e4cf'}/><Rect ref={a} x={170} y={-230} width={640} height={150} radius={25} fill={'#ffffff'} opacity={0}><Txt text={'页面与产品信息'} fontFamily={'Microsoft YaHei'} fontSize={45} fill={'#243850'}/></Rect><Rect ref={b} x={170} y={-30} width={640} height={150} radius={25} fill={'#ffffff'} opacity={0}><Txt text={'预算与执行安排'} fontFamily={'Microsoft YaHei'} fontSize={45} fill={'#243850'}/></Rect><Rect ref={c} x={170} y={170} width={640} height={150} radius={25} fill={'#ffffff'} opacity={0}><Txt text={'留时间观察和复盘'} fontFamily={'Microsoft YaHei'} fontSize={45} fill={'#243850'}/></Rect><Txt y={410} text={'观点整理 · 并非成功保证'} fontFamily={'Microsoft YaHei'} fontSize={32} fill={'#567084'}/></>);
 yield* a().opacity(1,.5);yield* waitFor(.8);yield* b().opacity(1,.5);yield* waitFor(.8);yield* c().opacity(1,.5);yield* waitFor(10.9);
});

