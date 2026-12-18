import * as z from "zarrita";
import { parquetRead, parquetReadObjects } from "hyparquet";

async function read(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(path);
  return response.arrayBuffer();
}

window.prepare = async () => {
  const roads = await parquetReadObjects({file: await read("roads.parquet"),utf8:false});
  for (let i = 0; i < 4096; i++) {
    const g = roads[i].geometry;
    if (roads[i].id !== i || g.coordinates[0] !== 7+i%64/128 ||
        g.coordinates[1] !== 46+Math.floor(i/64)/128)
      throw new Error("geometry mismatch");
  }
  window.roads = roads;
};

window.query = async ({kind, product, span}) => {
  performance.clearResourceTimings();
  const before = performance.memory.usedJSHeapSize;
  const start = performance.now();
  const n = product === "members" ? 21 : 1;
  const path = product + "/" + kind;
  const [first, last, lo, hi] = span;
  const jobs = [];
  let peak = before;
  function sample() { peak = Math.max(peak, performance.memory.usedJSHeapSize); }
  const out = new Float32Array((last-first)*(hi-lo)*n*2);
  const arr = kind === "zarr" ?
    await z.open(new z.FetchStore(new URL(path+"/",location.href).href),{kind:"array"}) : null;
  for(let t0=Math.floor(first/4); t0*4<last; t0++) {
    for(let p0=Math.floor(lo/256); p0*256<hi; p0++) {
      jobs.push((async () => {
        let chunk;
        if (arr) {
          chunk = (await arr.getChunk([t0,p0,0,0])).data;
        } else {
          chunk = new Float32Array(4*256*n*2);
          await parquetRead({file:await read(path+"/"+t0+"-"+p0+".parquet"),
                              onChunk:({columnData,rowStart})=>{chunk.set(columnData,rowStart);}});
        }
        if (chunk.length!==4*256*n*2) throw new Error("chunk size");
        for(let t=Math.max(first,t0*4);t<Math.min(last,t0*4+4);t++){
          for(let p=Math.max(lo,p0*256);p<Math.min(hi,p0*256+256);p++){
            const index=((t%4)*256+p%256)*n*2;
            const at=((t-first)*(hi-lo)+window.roads[p].id-lo)*n*2;
            for(let k=0;k<2*n;k++) out[at+k]=chunk[index+k];
          }
        }
        sample();
      })());
    }
  }
  await Promise.all(jobs);
  let count = 0;
  for(let i=0;i<out.length;i+=2) if(out[i]<=0 && out[i+1]>0.05) count++;
  sample();
  const elapsed_ms=performance.now()-start;
  const entries=performance.getEntriesByType("resource");
  const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",out)))
    .map(i=>i.toString(16).padStart(2,"0")).join("");
  return {elapsed_ms,heap_growth:peak-before,requests:entries.length,
          transfers:entries.filter(e=>e.transferSize>0).length,
          wire_bytes:entries.reduce((s,e)=>s+e.transferSize,0),digest,
          joint: n===1?null:count/(out.length/2)};
};

// Production schema 1. Exercise static reads independently of Python/xarray.
window.validateForecast = async () => {
  const geo = await parquetReadObjects({file: await read("samples.parquet"),
    columns:["sample_id","supported","geometry"], utf8:false});
  const array = async (path) => {
    const store = new z.FetchStore(new URL(path + "/", location.href).href);
    return z.get(await z.open(store, {kind:"array"}));
  };
  const [ids,temp,water,prob,mean] = await Promise.all([
    "members/member","members/surface_temperature","members/free_water",
    "events/cold_and_wet","summaries/surface_temperature_mean"
  ].map(array));
  const [sites,n,times] = temp.shape;
  if (geo.length !== sites || new Set(geo.map(r => r.sample_id)).size !== sites ||
      ids.data.length !== n || ids.data.some((v,i)=>Number(v)!==i))
    throw new Error("identity or geometry mismatch");
  let valid=0, masked=0, error=0;
  for(let p=0; p<sites; p++) {
    const point=geo[p];
    if(point.geometry.type!=="Point") throw new Error("geometry type");
    for(let t=0;t<times;t++) {
      let count=0, total=0;
      for(let m=0;m<n;m++) {
        const k=(p*n+m)*times+t;
        if(temp.data[k]<=0 && water.data[k]>0) count++;
        total+=temp.data[k];
      }
      const joint=prob.data[p*times+t], average=mean.data[p*times+t];
      if(!point.supported) {
        if(!Number.isNaN(joint)||!Number.isNaN(average)||!Number.isNaN(total))
          throw new Error("unmasked unsupported segment");
        masked++;
      } else {
        const delta=Math.abs(total/n-average);
        if(!(delta<1e-5 && Math.abs(count/n-joint)<1e-6))
          throw new Error("joint or mean mismatch");
        error=Math.max(error,delta);
        valid++;
      }
    }
  }
  return {sites,n,times,valid,masked,max_mean_error:error};
};

// Read two adjacent map frames from the original national Zarr chunks.
// Geometry is a spatial subset with explicit global row numbers.
window.roadViewport = async () => {
  performance.setResourceTimingBufferSize(4096);
  performance.clearResourceTimings();
  const metrics = (start) => {
    const entries = performance.getEntriesByType("resource");
    return {
      ms: performance.now() - start,
      requests: entries.length,
      transfers: entries.filter(e => e.transferSize > 0).length,
      wire_bytes: entries.reduce((s, e) => s + e.transferSize, 0),
    };
  };
  const start = performance.now();
  const open = path => z.open.v3(
    new z.FetchStore(new URL(path + "/", location.href).href), {kind: "array"});
  const [roads, ids, state, flags] = await Promise.all([
    read("samples.parquet").then(file => parquetReadObjects({
      file, columns: ["sample_id", "row", "geometry", "supported"], utf8: false
    })),
    open("member").then(a => z.get(a)), open("state"), open("conditions"),
  ]);
  const members = ids.data.length;
  if (ids.data.some((v, i) => Number(v) !== i) ||
      new Set(roads.map(r => r.sample_id)).size !== roads.length ||
      roads.some((r, i) => r.geometry.type !== "Point" ||
        !Number.isInteger(r.row) || r.row < 0 || r.row >= state.shape[0] ||
        (i > 0 && r.row <= roads[i-1].row))) {
    throw new Error("invalid sample or member identity");
  }
  const setup = metrics(start);
  const frames = [];
  for (const slot of [0, 1, 0]) {
    performance.clearResourceTimings();
    const mark = performance.now();
    const count = members * roads.length;
    const data = new Uint8Array(2 * count);
    const work = [];
    for (const [field, array] of [state, flags].entries()) {
      const [size, width, steps] = array.chunks;
      if (width !== members || slot >= steps) throw new Error("invalid chunk layout");
      const byBlock = new Map();
      roads.forEach(({row}, i) => {
        const block = Math.floor(row / size);
        if (!byBlock.has(block)) byBlock.set(block, []);
        byBlock.get(block).push(i);
      });
      for (const [block, rows] of byBlock) {
        work.push(array.getChunk([block, 0, 0]).then(chunk => {
          for (const i of rows) {
            for (let m = 0; m < members; m++) {
              const index = ((roads[i].row % size) * members + m) * steps + slot;
              const code = chunk.data[index];
              if (!field && (code > 0) !== roads[i].supported) {
                throw new Error("inconsistent state mask");
              }
              data[field * count + i * members + m] = code;
            }
          }
        }));
      }
    }
    await Promise.all(work);
    const timing = metrics(mark);
    const hash = await crypto.subtle.digest("SHA-256", data);
    const digest = Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, "0")).join("");
    frames.push({slot, ...timing, digest});
  }
  return {samples: roads.length, supported: roads.filter(r => r.supported).length,
          members, setup, frames};
};
