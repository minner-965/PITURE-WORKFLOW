import {makeScene2D, Rect, Circle, Txt, Line} from '@motion-canvas/2d';
import {all, createRef, waitFor} from '@motion-canvas/core';
export default makeScene2D(function* (view) {
 const can=createRef<Rect>(), bottom=createRef<Rect>(), date=createRef<Rect>(), batch=createRef<Rect>(), hint=createRef<Txt>();
 view.add(<>
  <Rect width={1080} height={1080} fill={'#0b1c2e'}/>
  <Circle x={430} y={-380} width={550} height={550} fill={'#17354b'} opacity={0.42}/>
  <Circle x={-460} y={450} width={500} height={500} fill={'#142f42'} opacity={0.6}/>
  <Txt y={-428} text={'先看罐底喷码'} fill={'#f8f6ee'} fontFamily={'Microsoft YaHei'} fontWeight={700} fontSize={58}/>
  <Txt y={-361} text={'核对生产日期与批号'} fill={'#a9c3ce'} fontFamily={'Microsoft YaHei'} fontSize={28}/>
  <Rect ref={can} y={20} width={370} height={480} radius={26} fill={'#e7e5da'} stroke={'#a6b5b7'} lineWidth={4}>
   <Rect y={-222} width={372} height={45} radius={16} fill={'#aebcb9'} />
   <Rect y={-230} width={370} height={22} radius={11} fill={'#e9ede3'}/>
   <Rect y={5} width={340} height={220} fill={'#f7f4e9'}/>
   <Line points={[[-100,-30],[100,-30]]} stroke={'#c5d4ca'} lineWidth={5}/>
   <Line points={[[-65,15],[65,15]]} stroke={'#c5d4ca'} lineWidth={5}/>
   <Txt y={76} text={'配方奶粉'} fontFamily={'Microsoft YaHei'} fontSize={28} fill={'#788f8a'}/>
   <Rect y={225} width={367} height={24} radius={10} fill={'#aebcb9'}/>
  </Rect>
  <Rect ref={bottom} y={35} width={700} height={700} opacity={0} scale={0.65}>
   <Circle width={690} height={690} fill={'#afbbb8'} stroke={'#e4ebe4'} lineWidth={10}/>
   <Circle width={630} height={630} fill={'#d7ded6'} stroke={'#8f9e9b'} lineWidth={7}/>
   <Circle width={574} height={574} fill={'#edf0e8'} stroke={'#bcc9c1'} lineWidth={4}/>
   <Rect ref={date} x={10} y={-72} width={480} height={102} radius={16} fill={'#d3b76b'} opacity={0}/>
   <Rect ref={batch} x={10} y={67} width={480} height={102} radius={16} fill={'#d3b76b'} opacity={0}/>
   <Txt x={-145} y={-143} text={'生产日期'} fontFamily={'Microsoft YaHei'} fontSize={26} fill={'#596b68'}/>
   <Txt y={-70} text={'2025-12-10'} fontFamily={'Consolas'} fontWeight={700} fontSize={55} fill={'#243b3c'}/>
   <Txt x={-165} y={0} text={'批号'} fontFamily={'Microsoft YaHei'} fontSize={26} fill={'#596b68'}/>
   <Txt y={70} text={'53440017Y1'} fontFamily={'Consolas'} fontWeight={700} fontSize={55} fill={'#243b3c'}/>
  </Rect>
  <Txt ref={hint} y={455} text={'示意动画 · 请以实物喷码为准'} fontFamily={'Microsoft YaHei'} fontSize={25} fill={'#a8c3cb'}/>
 </>);
 yield* waitFor(1.2);
 yield* all(can().rotation(13,0.65),can().scale(0.82,0.65),can().opacity(0,0.65), bottom().opacity(1,0.65),bottom().scale(1,0.65));
 yield* waitFor(0.45);
 yield* date().opacity(0.72,0.55);
 yield* waitFor(0.7);
 yield* batch().opacity(0.72,0.55);
 yield* waitFor(5.5);
});
