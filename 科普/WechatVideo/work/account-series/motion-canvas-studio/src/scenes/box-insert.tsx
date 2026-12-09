import {makeScene2D, Rect, Circle, Txt, Line} from '@motion-canvas/2d';
import {all, createRef, waitFor} from '@motion-canvas/core';

// The object is drawn in plan view: each bottle shares its recess centre.
export default makeScene2D(function* (view) {
  const single = createRef<Rect>();
  const double = createRef<Rect>();
  const singleBottle = createRef<Rect>();
  const doubleBottles = createRef<Rect>();
  const labelOne = createRef<Txt>();
  const labelTwo = createRef<Txt>();
  const bottle = (x: number) => <>
    <Rect x={x} y={24} width={176} height={378} radius={79} fill={'#a9aaa2'} opacity={0.27}/>
    <Rect x={x} y={12} width={154} height={350} radius={63} fill={'#f9f6e9'} stroke={'#c7c2ae'} lineWidth={3}/>
    <Rect x={x} y={-168} width={106} height={64} radius={13} fill={'#d8c69e'} stroke={'#b9a57e'} lineWidth={3}/>
    <Rect x={x} y={-169} width={92} height={44} radius={9} fill={'#eee5d0'}/>
    <Rect x={x} y={32} width={148} height={116} fill={'#e9e1ce'}/>
    <Line points={[[x-48, 15],[x+48,15]]} stroke={'#c1aa7b'} lineWidth={3}/>
    <Line points={[[x-35, 32],[x+35,32]]} stroke={'#c1aa7b'} lineWidth={2}/>
    <Line points={[[x-25, 48],[x+25,48]]} stroke={'#c1aa7b'} lineWidth={2}/>
    <Rect x={x-48} y={-25} width={10} height={188} radius={5} fill={'#ffffff'} opacity={0.42}/>
  </>;
  const recess = (x: number) => <>
    <Rect x={x} y={15} width={194} height={414} radius={88} fill={'#a49d86'} />
    <Rect x={x} y={8} width={184} height={400} radius={84} fill={'#b8b19b'} stroke={'#766e5b'} lineWidth={5}/>
    <Rect x={x} y={3} width={170} height={386} radius={76} fill={'#c0b9a5'} />
  </>;
  view.add(<>
    <Rect width={1080} height={1080} fill={'#f1eee6'}/>
    <Circle x={-440} y={-395} width={210} height={210} fill={'#e5e2d7'}/>
    <Circle x={450} y={420} width={260} height={260} fill={'#e7e3d8'}/>
    <Rect y={52} width={716} height={700} radius={26} fill={'#859187'} opacity={0.18}/>
    <Rect y={32} width={716} height={700} radius={26} fill={'#52675a'} stroke={'#344a3d'} lineWidth={5}/>
    <Rect y={24} width={660} height={644} radius={15} fill={'#d6d0bc'} stroke={'#eadfca'} lineWidth={5}/>
    <Rect y={25} width={620} height={604} radius={8} fill={'#cdc6b1'} stroke={'#bcb39d'} lineWidth={2}/>
    <Rect ref={single} width={620} height={604} fill={'#00000000'}>
      {recess(0)}<Rect ref={singleBottle} width={620} height={604} fill={'#00000000'}>{bottle(0)}</Rect>
    </Rect>
    <Rect ref={double} width={620} height={604} fill={'#00000000'} opacity={0}>
      {recess(-145)}{recess(145)}<Rect ref={doubleBottles} width={620} height={604} fill={'#00000000'} opacity={0}>{bottle(-145)}{bottle(145)}</Rect>
    </Rect>
    <Txt ref={labelOne} text={'单卡位'} x={0} y={-350} fontFamily={'Microsoft YaHei'} fontSize={40} fontWeight={700} fill={'#53665a'}/>
    <Txt ref={labelTwo} text={'双卡位'} x={0} y={-350} fontFamily={'Microsoft YaHei'} fontSize={40} fontWeight={700} fill={'#53665a'} opacity={0}/>
  </>);
  yield* waitFor(2.3);
  // Raise the bottle away to reveal the single recess.
  yield* all(singleBottle().y(-80, 0.45), singleBottle().opacity(0, 0.45));
  yield* waitFor(0.4);
  // Replace the insert while empty, making the two recesses visible first.
  yield* all(single().opacity(0, 0.3), double().opacity(1, 0.3), labelOne().opacity(0, 0.3), labelTwo().opacity(1, 0.3));
  yield* waitFor(0.35);
  doubleBottles().y(-65);
  yield* all(doubleBottles().y(0, 0.45), doubleBottles().opacity(1, 0.45));
  yield* waitFor(2.1);
});


