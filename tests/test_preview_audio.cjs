const assert=require('node:assert/strict');
const {SeamlessPreviewAudio}=require('../static/preview-audio.js');
class Player {
  constructor(){Object.assign(this,{events:{},dataset:{},paused:false,ended:false,currentTime:2.5,duration:9,loop:true,volume:.8,muted:false,playbackRate:1});}
  addEventListener(name,handler){(this.events[name]??=[]).push(handler);}
  emit(name,event={}){for(const handler of this.events[name]||[])handler(event);}
}
class Context {
  constructor(){this.state='running';this.destination={};this.sources=[];this.mediaSources=0;}
  resume(){return Promise.resolve();}
  createGain(){return {gain:{value:1},connect(){}};}
  createMediaElementSource(){this.mediaSources++;return {connect(){}};}
  decodeAudioData(){return Promise.resolve({duration:9});}
  createBufferSource(){const s={playbackRate:{value:1},connect(){},disconnect(){},start(...args){this.startArgs=args;},stop(){this.stopped=true;}};this.sources.push(s);return s;}
}
const good=async()=>({ok:true,arrayBuffer:async()=>new ArrayBuffer(8)});
(async()=>{
  const p=new Player(),audio=new SeamlessPreviewAudio(p,{Context,fetcher:good});
  await audio.load('media/test/audio');
  const c=audio.context,first=c.sources[0];
  assert.equal(first.loop,true);assert.equal(first.loopEnd,9);assert.deepEqual(first.startArgs,[0,2.5]);
  assert.equal(audio.nativeGain.gain.value,0);assert.equal(audio.gain.gain.value,.8);
  p.currentTime=8.8;p.emit('timeupdate');p.currentTime=0;p.emit('seeking');p.emit('seeked');p.emit('playing');
  assert.equal(c.sources.length,1,'native loop must not interrupt the continuous audio source');
  assert(!first.stopped);
  p.muted=true;p.emit('volumechange');assert.equal(audio.gain.gain.value,0);
  p.muted=false;p.volume=.3;p.emit('volumechange');assert.equal(audio.gain.gain.value,.3);
  p.paused=true;p.emit('pause');assert(first.stopped);
  p.currentTime=1;p.paused=false;p.emit('playing');assert.deepEqual(c.sources.at(-1).startArgs,[0,1]);
  p.currentTime=4;p.emit('pointerdown');p.emit('seeking');p.emit('seeked');p.emit('pointerup');
  assert.deepEqual(c.sources.at(-1).startArgs,[0,4]);
  p.playbackRate=1.5;p.emit('ratechange');assert.equal(c.sources.at(-1).playbackRate.value,1.5);
  audio.clear();assert(c.sources.at(-1).stopped);assert.equal(audio.nativeGain.gain.value,1);
  assert.equal(p.dataset.audioLoop,'native');
  await audio.load('media/test/audio');assert.equal(c.mediaSources,1,'reuse the element audio node across openings');
  audio.fetcher=async()=>({ok:false});await audio.load('media/test/audio');
  assert.equal(audio.nativeGain.gain.value,1);assert.equal(audio.buffer,null);
  let resolve;
  audio.fetcher=()=>new Promise(r=>{resolve=r;});
  const pending=audio.load('media/test/audio');audio.clear();resolve(await good());await pending;
  assert.equal(audio.buffer,null,'a closed player must not be restarted by a late fetch');
  console.log('Audio checks passed: continuous loop, pause/play, seek, volume/mute, rate, fallback, reopening and stale response.');
})().catch(error=>{console.error(error);process.exitCode=1;});
