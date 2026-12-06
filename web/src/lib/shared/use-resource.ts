'use client';
import {useCallback,useEffect,useState} from 'react';
import {accessFailure,beginResource,finishResource,failResource,visibleResource,type ResourceRecord} from './resource-state.ts';

type Options<T>={scope:string;enabled:boolean;load:()=>Promise<T>;describeError:(error:unknown)=>string;retain?:boolean};
/** Scope includes identity, permission set and query. Pass a stable load callback. */
export function useResource<T>({scope,enabled,load,describeError,retain=true}:Options<T>){
  const [stored,setStored]=useState<ResourceRecord<T>|null>(null);
  const [revision,setRevision]=useState(0);
  const refresh=useCallback(()=>setRevision(value=>value+1),[]);
  useEffect(()=>{
    if(!enabled){setStored(null);return;}
    let active=true;
    setStored(previous=>beginResource(previous,scope,revision,retain));
    void (async()=>{
      try{
        const data=await load();
        if(active)setStored(previous=>previous?.scope===scope&&previous.revision===revision?finishResource(previous,data):previous);
      }catch(error){
        if(active)setStored(previous=>previous?.scope===scope&&previous.revision===revision?failResource(previous,describeError(error),accessFailure(error)):previous);
      }
    })();
    return ()=>{active=false;};
  },[scope,enabled,load,describeError,retain,revision]);
  return {...visibleResource(stored,scope,revision,enabled,retain),refresh};
}
