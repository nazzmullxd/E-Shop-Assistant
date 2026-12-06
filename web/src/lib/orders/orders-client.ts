import {isRecord as object,isArray,isPositiveId as positive,isPage,isConsistentPage,type Page,isPositiveQuantity as quantity,isNonemptyString as text,isNullableString as optional,isTimestamp as timestamp,isMember} from '../shared/wire-validation.ts';
export type OrderStatus='pending'|'confirmed'|'processing'|'packed'|'out_for_delivery'|'delivered'|'cancelled'|'failed_delivery';
export type PaymentStatus='unpaid'|'pending'|'pending_review'|'paid'|'partially_paid'|'failed'|'cancelled'|'refund_pending'|'partially_refunded'|'refunded';
export type OrderItem={id:number;product_name:string;variant_name:string|null;sku:string|null;unit_code:string;package_content:string|null;quantity:string;unit_price:string;line_total:string};
export type OrderSummary={id:number;order_number:string;status:OrderStatus;payment_method:string|null;payment_status:PaymentStatus;paid_amount:string;subtotal_amount:string;discount_amount:string;delivery_fee:string;total_amount:string;currency:'BDT';created_at:string;updated_at:string;items:OrderItem[]};
export type OrderEvent={old_status:OrderStatus|null;new_status:OrderStatus;note:string|null;created_at:string};
export type OrderDetail=OrderSummary&{address_id:number|null;delivery_zone_id:number|null;recipient_name:string;recipient_phone:string;address_line1:string;address_line2:string|null;area:string|null;city:string;postal_code:string|null;delivery_instructions:string|null;customer_note:string|null;cancelled_at:string|null;status_history:OrderEvent[]};
export type TrackingEvent={previous_status:OrderStatus|null;status:OrderStatus;note:string|null;occurred_at:string};
export type OrderTracking={order_id:number;order_number:string;status:OrderStatus;payment_method:string|null;payment_status:PaymentStatus;delivery_fee:string;total_amount:string;currency:'BDT';placed_at:string;last_updated_at:string;events:TrackingEvent[]};
export type OrderPage=Page<OrderSummary>;
type OrdersClientContract = {
  list(page?:number):Promise<OrderPage>;
  detail(orderId:number):Promise<OrderDetail>;
  tracking(orderId:number):Promise<OrderTracking>;
  cancel(orderId:number):Promise<OrderDetail>;
};
/** N07: customer-owned orders, immutable snapshots, and backend status events.
 * Call only through the existing authenticated CustomerSession.request transport.
 * No customer ID, price, shipping fee, or order status is supplied by the browser.
 */
export class OrdersContractError extends Error {
  constructor(message:string='The order service returned an unexpected response.') {
    super(message); this.name='OrdersContractError';
  }
}
function fail(message?:string):never {throw new OrdersContractError(message);}
const money=(x:unknown)=>typeof x==='string'&&/^(?:0|[1-9]\d{0,11})(?:\.\d{1,2})?$/.test(x);
const maybeTimestamp=(x:unknown)=>x===null||timestamp(x);
const statuses=new Set(['pending','confirmed','processing','packed','out_for_delivery','delivered','cancelled','failed_delivery']);
const paymentStatuses=new Set(['unpaid','pending','pending_review','paid','partially_paid','failed','cancelled','refund_pending','partially_refunded','refunded']);
function positiveId(raw:unknown){if(!positive(raw))throw new TypeError('Choose a valid order.');return raw;}
function pageNumber(raw:unknown){if(!positive(raw)||raw>1000000)throw new TypeError('Choose a valid order-history page.');return raw;}
function checkedItem(raw:unknown):OrderItem {
  if(!object(raw)||!positive(raw.id)||!text(raw.product_name)||!optional(raw.variant_name)||
    !optional(raw.sku)||!text(raw.unit_code)||!optional(raw.package_content)||
    !quantity(raw.quantity)||!money(raw.unit_price)||!money(raw.line_total))fail();
  return raw as OrderItem;
}
function checkedSummary(raw:unknown):OrderSummary & Record<string,unknown> {
  if(!object(raw)||!positive(raw.id)||!text(raw.order_number)||!isMember(statuses,raw.status)||
    !optional(raw.payment_method)||!isMember(paymentStatuses,raw.payment_status)||
    !money(raw.paid_amount)||!money(raw.subtotal_amount)||!money(raw.discount_amount)||
    !money(raw.delivery_fee)||!money(raw.total_amount)||raw.currency!=='BDT'||
    !timestamp(raw.created_at)||!timestamp(raw.updated_at)||!isArray(raw.items))fail();
  const seen=new Set();
  for(const item of raw.items){const validated=checkedItem(item);if(seen.has(validated.id))fail('Duplicate order item.');seen.add(validated.id);}
  return raw as OrderSummary & Record<string,unknown>;
}
function checkedHistory(raw:unknown){
  if(!object(raw)||!(raw.old_status===null||isMember(statuses,raw.old_status))||
    !isMember(statuses,raw.new_status)||!optional(raw.note)||!timestamp(raw.created_at))fail();
}
export function checkedOrderPage(raw: unknown):OrderPage {
  if(!object(raw)||!isArray(raw.data)||!object(raw.pagination))fail();
  if(!isPage(raw)||!isConsistentPage(raw))fail('Order pagination metadata is invalid.');
  const ids=new Set();
  for(const order of raw.data){const validated=checkedSummary(order);if(ids.has(validated.id))fail('Duplicate order.');ids.add(validated.id);}
  return raw as OrderPage;
}
export function checkedOrderDetail(raw: unknown):OrderDetail {
  if(!object(raw)||!object(raw.data))fail();
  const order=checkedSummary(raw.data);
  if(!(order.address_id===null||positive(order.address_id))||
    !(order.delivery_zone_id===null||positive(order.delivery_zone_id))||
    !text(order.recipient_name)||!text(order.recipient_phone)||!text(order.address_line1)||
    !optional(order.address_line2)||!optional(order.area)||!text(order.city)||
    !optional(order.postal_code)||!optional(order.delivery_instructions)||
    !optional(order.customer_note)||!maybeTimestamp(order.cancelled_at)||
    !isArray(order.status_history))fail();
  for(const event of order.status_history)checkedHistory(event);
  return order as OrderDetail;
}
export function checkedTracking(raw: unknown):OrderTracking {
  if(!object(raw)||!object(raw.data))fail();
  const track=raw.data;
  if(!positive(track.order_id)||!text(track.order_number)||!isMember(statuses,track.status)||
    !optional(track.payment_method)||!isMember(paymentStatuses,track.payment_status)||
    !money(track.delivery_fee)||!money(track.total_amount)||track.currency!=='BDT'||
    !timestamp(track.placed_at)||!timestamp(track.last_updated_at)||!isArray(track.events))fail();
  for(const event of track.events){
    if(!object(event)||!(event.previous_status===null||isMember(statuses,event.previous_status))||
      !isMember(statuses,event.status)||!optional(event.note)||!timestamp(event.occurred_at))fail();
  }
  return track as OrderTracking;
}
export function checkedTrackingForOrder(tracking:OrderTracking,order:OrderDetail):OrderTracking {
  if(tracking.order_id!==order.id||tracking.order_number!==order.order_number||
    tracking.currency!==order.currency||tracking.total_amount!==order.total_amount||
    tracking.delivery_fee!==order.delivery_fee)fail('Tracking data does not match the selected order.');
  // Do not require identical status: a manager may transition the order between GETs.
  return tracking;
}
export function orderStatusLabel(status:OrderStatus):string {
  const labels={pending:'Pending',confirmed:'Confirmed',processing:'Processing',packed:'Packed',
    out_for_delivery:'Out for delivery',delivered:'Delivered',cancelled:'Cancelled',failed_delivery:'Failed delivery'};
  return labels[status as keyof typeof labels]??'Status unavailable';
}
export function formatOrderDate(date:string):string {return timestamp(date)?new Date(date).toLocaleString('en-BD'):'Date unavailable';}
export function canRequestCancellation(order:OrderDetail|null):boolean {return order?.status==='pending';}
export function createOrdersClient(request:(path:string,options?:{method?:string})=>Promise<unknown>):OrdersClientContract {
  if(typeof request!=='function')throw new TypeError('An authenticated customer request is required.');
  const base='/customers/me/orders';
  return Object.freeze<OrdersClientContract>({
    async list(page=1){
      const result=checkedOrderPage(await request(`${base}?page=${pageNumber(page)}&page_size=10`));
      if(result.pagination.page!==page)fail('Order page does not match the requested page.');
      return result;
    },
    async detail(orderId){
      const id=positiveId(orderId);
      const result=checkedOrderDetail(await request(`${base}/${id}`));
      if(result.id!==id)fail('Order details do not match the requested order.');
      return result;
    },
    async tracking(orderId){
      const id=positiveId(orderId);
      const result=checkedTracking(await request(`${base}/${id}/tracking`));
      if(result.order_id!==id)fail('Order tracking does not match the requested order.');
      return result;
    },
    async cancel(orderId){
      const id=positiveId(orderId);
      const result=checkedOrderDetail(await request(`${base}/${id}/cancel`,{method:'POST'}));
      if(result.id!==id)fail('Cancellation response does not match the requested order.');
      // Never invent a cancelled status; require the backend's confirmed result.
      if(result.status!=='cancelled')fail('The server has not confirmed cancellation. Refresh the order.');
      return result;
    },
  });
}
