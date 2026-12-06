import type {AdminPage,ManagerOrderSummary} from './order-delivery-client.ts';
import type {OrderStatus} from '../orders/orders-client.ts';
import {isPositiveId as validId} from '../shared/wire-validation.ts';
export type ManagerRole='support'|'inventory'|'manager'|'super_admin';
export type ManagerIdentity={id:number;full_name:string;email?:string|null;role:ManagerRole};
export type ManagerLink={readonly label:string;readonly href:string;readonly permission:string|null};
export type DashboardMetric={readonly key:string;readonly label:string;readonly permission:string;readonly href:string;readonly path:string};
// Keep manager-only navigation and dashboard metrics bound to backend effective permissions.
export const MANAGER_ROLES:readonly ManagerRole[]=Object.freeze(['support','inventory','manager','super_admin']);
export const PERMISSIONS:{readonly catalog:string;readonly inventory:string;readonly orders:string;readonly delivery:string}=Object.freeze({
  catalog:'catalog.products.read',inventory:'inventory.read',orders:'orders.read',delivery:'delivery.manage',
});
export const MANAGER_LINKS:readonly ManagerLink[]=Object.freeze([
  {label:'Dashboard',href:'/manager',permission:null},
  {label:'Categories',href:'/manager/categories',permission:PERMISSIONS.catalog},
  {label:'Products',href:'/manager/products',permission:PERMISSIONS.catalog},
  {label:'Inventory',href:'/manager/inventory',permission:PERMISSIONS.inventory},
  {label:'Orders',href:'/manager/orders',permission:PERMISSIONS.orders},
  {label:'Delivery',href:'/manager/delivery',permission:PERMISSIONS.delivery},
  {label:'AI agent',href:'/manager/assistant',permission:'assistant.manager.use'},
  {label:'Customer support',href:'/manager/support',permission:'support.tickets.read'},
  {label:'Published help',href:'/manager/knowledge',permission:'knowledge_base.manage'},
  {label:'Support agent',href:'/manager/support-assistant',permission:'assistant.support.use'},
  {label:'Account security',href:'/manager/security',permission:null},
  {label:'Staff accounts',href:'/manager/team',permission:'team.manage'},
  {label:'Authentication events',href:'/manager/auth-events',permission:'auth_audit.read'},
]);
export function isManagerRole(role:unknown):role is ManagerRole {return MANAGER_ROLES.includes(role as ManagerRole);}
export function normalizePermissions(value:unknown):string[]|null {
  if (!Array.isArray(value) || value.some(p=>typeof p!=='string'||!p||p.length>120)) return null;
  return [...new Set(value)];
}
export function canManage(user:unknown,permissions:string[]|null,permission:string|null=null):boolean {
  return isManagerRole((user as {role?:unknown}|null)?.role) && Array.isArray(permissions) &&
    (permission===null || permissions.includes(permission));
}
export function requiredManagerPermission(pathname:string):string|null|undefined {
  if(pathname==='/manager') return null;
  if(pathname==='/manager/categories'||pathname==='/manager/products'||/^\/manager\/products\/[^/]+$/.test(pathname)) return PERMISSIONS.catalog;
  if(pathname==='/manager/inventory')return PERMISSIONS.inventory;
  if(pathname==='/manager/orders'||/^\/manager\/orders\/[^/]+$/.test(pathname))return PERMISSIONS.orders;
  if(pathname==='/manager/delivery')return PERMISSIONS.delivery;
  if(pathname==='/manager/assistant')return 'assistant.manager.use';
  if(pathname==='/manager/support')return 'support.tickets.read';
  if(pathname==='/manager/knowledge')return 'knowledge_base.manage';
  if(pathname==='/manager/support-assistant')return 'assistant.support.use';
  if(pathname==='/manager/security')return null;
  if(pathname==='/manager/team')return 'team.manage';
  if(pathname==='/manager/auth-events')return 'auth_audit.read';
  return undefined; // Other paths are still protected by the manager role; Next's own 404 is authoritative.
}
export function safeManagerReturnTo(value:unknown):string {
  if(typeof value!=='string'||!value.startsWith('/manager')||value.startsWith('//')||value.includes('\\')||
    /[\x00-\x1f]/.test(value)||/%2f|%5c|%0d|%0a/i.test(value))return '/manager';
  let url;
  try{url=new URL(value,'https://local.invalid');}catch{return '/manager';}
  if(url.origin!=='https://local.invalid'||url.pathname==='/manager/login'||
     requiredManagerPermission(url.pathname)===undefined)return '/manager';
  return url.pathname; // Drop all query/fragment params to avoid token/redirect leakage.
}
export function managerLoginHref(path:string):string {const safe=safeManagerReturnTo(path);return safe==='/manager'?'/manager/login':'/manager/login?next='+encodeURIComponent(safe);}
export const DASHBOARD_METRICS:readonly DashboardMetric[]=Object.freeze([
  {key:'products',label:'Products',permission:PERMISSIONS.catalog,href:'/manager/products',path:'/admin/catalog/products?page=1&page_size=1'},
  {key:'categories',label:'Categories',permission:PERMISSIONS.catalog,href:'/manager/categories',path:'/admin/catalog/categories?page=1&page_size=1'},
  {key:'orders',label:'Orders',permission:PERMISSIONS.orders,href:'/manager/orders',path:'/admin/orders?page=1&page_size=1'},
  {key:'alerts',label:'Inventory alerts',permission:PERMISSIONS.inventory,href:'/manager/inventory',path:'/admin/inventory/alerts?page=1&per_page=1'},
]);
export function metricTotal(payload:unknown):number|null {
  const count=(payload as {pagination?:{total_items?:unknown}}|null)?.pagination?.total_items;
  return typeof count==='number'&&Number.isSafeInteger(count)&&count>=0?count:null;
}

export type ManagerSection={readonly title:string;readonly items:readonly {readonly href:string;readonly icon:string}[]};
/** UI02 navigation metadata only; access checks remain in workspace-access.ts. */
export const MANAGER_SECTIONS:readonly ManagerSection[]=Object.freeze([
  Object.freeze({title:'Workspace',items:Object.freeze([{href:'/manager',icon:'grid'}])}),
  Object.freeze({title:'Catalog',items:Object.freeze([{href:'/manager/categories',icon:'layers'},{href:'/manager/products',icon:'box'}])}),
  Object.freeze({title:'Operations',items:Object.freeze([{href:'/manager/inventory',icon:'warehouse'},{href:'/manager/orders',icon:'clipboard'},{href:'/manager/delivery',icon:'truck'}])}),
  Object.freeze({title:'Assistance',items:Object.freeze([{href:'/manager/assistant',icon:'agent'},{href:'/manager/support',icon:'support'},{href:'/manager/knowledge',icon:'book'},{href:'/manager/support-assistant',icon:'agent'}])}),
  Object.freeze({title:'Administration',items:Object.freeze([{href:'/manager/security',icon:'lock'},{href:'/manager/team',icon:'user'},{href:'/manager/auth-events',icon:'clock'}])}),
]);
export function managerPageInfo(path:string):{title:string;parent:string|null;href:string} {
  if(path==='/manager')return {title:'Overview',parent:null,href:'/manager'};
  if(path==='/manager/categories')return {title:'Categories',parent:'Catalog',href:'/manager/categories'};
  if(path==='/manager/products')return {title:'Products',parent:'Catalog',href:'/manager/products'};
  if(/^\/manager\/products\/[^/]+$/.test(path))return {title:'Product details',parent:'Products',href:'/manager/products'};
  if(path==='/manager/inventory')return {title:'Inventory',parent:'Operations',href:'/manager/inventory'};
  if(path==='/manager/orders')return {title:'Orders',parent:'Operations',href:'/manager/orders'};
  if(/^\/manager\/orders\/[^/]+$/.test(path))return {title:'Order details',parent:'Orders',href:'/manager/orders'};
  if(path==='/manager/delivery')return {title:'Delivery',parent:'Operations',href:'/manager/delivery'};
  if(path==='/manager/assistant')return {title:'AI agent',parent:'Assistance',href:'/manager/assistant'};
  if(path==='/manager/support')return {title:'Customer support',parent:'Assistance',href:'/manager/support'};
  if(path==='/manager/knowledge')return {title:'Published help',parent:'Assistance',href:'/manager/knowledge'};
  if(path==='/manager/support-assistant')return {title:'Support agent',parent:'Assistance',href:'/manager/support-assistant'};
  if(path==='/manager/security')return {title:'Account security',parent:null,href:'/manager/security'};
  if(path==='/manager/team')return {title:'Staff accounts',parent:null,href:'/manager/team'};
  if(path==='/manager/auth-events')return {title:'Authentication events',parent:null,href:'/manager/auth-events'};
  return {title:'Workspace',parent:null,href:'/manager'};
}
export function activeManagerLink(path:string,href:string):boolean {
  return path===href || (href!=='/manager'&&path.startsWith(href+'/'));
}
export function managerInitials(name:string|undefined|null):string {
  if(typeof name!=='string')return 'ST';
  const parts=name.trim().split(/\s+/).filter(Boolean);
  return parts.length?parts.slice(0,2).map(part=>part.charAt(0).toUpperCase()).join(''):'ST';
}

export type DashboardOrder={id:number;number:string;status:OrderStatus;placedAt:string;total:string;currency:string};
export type DashboardAlert={kind:string;variantId:number;batchId:number|null;quantity:string|null;expiryDate:string|null};
/** Strictly display existing validated backend records; never calculate business metrics. */
const kinds=new Set(['low_stock','expiring','expired','quarantined']);
export function dashboardRecentOrders(page:AdminPage<ManagerOrderSummary>,limit:number=5):DashboardOrder[] {
  if(!page||!Array.isArray(page.data))throw new TypeError('Invalid order page.');
  return page.data.slice(0,limit).map(order=>({
    id:order.id,number:order.order_number,status:order.status,
    placedAt:order.created_at,total:order.total_amount,currency:order.currency,
  }));
}
export function dashboardStockAlerts(page:{data:unknown[]},limit:number=5):DashboardAlert[] {
  if(!page||!Array.isArray(page.data))throw new TypeError('Invalid alert page.');
  return page.data.slice(0,limit).map(raw=>{
    const row=raw as {kind:string;variant_id:unknown;batch_id:unknown;quantity:unknown;expiry_date:unknown}|null;
    if(!row||!kinds.has(row.kind)||!validId(row.variant_id)||
       !(row.batch_id===null||validId(row.batch_id))||
       !(row.quantity===null||typeof row.quantity==='string')||
       !(row.expiry_date===null||typeof row.expiry_date==='string')){
      throw new TypeError('Invalid inventory alert record.');
    }
    return {kind:row.kind,variantId:row.variant_id,batchId:row.batch_id,quantity:row.quantity,expiryDate:row.expiry_date};
  });
}
export const dashboardAlertLabel=(kind:string):string=>({low_stock:'Low stock',expiring:'Expiring soon',expired:'Expired stock',quarantined:'Quarantined'} as Record<string,string>)[kind]??'Inventory alert';

export function staffRoleLabel(role: ManagerRole | undefined): string {
  return ({support:'Support',inventory:'Inventory',manager:'Manager',super_admin:'Super admin'} as const)[role ?? 'manager'];
}
