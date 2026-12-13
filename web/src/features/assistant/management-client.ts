import type { SupportRequest } from '../support/support-client.ts';
import { isRecord, isString, isNonnegativeInteger } from '../../lib/wire-validation.ts';

export type AgentRecord = { title: string; detail: string; href: string };
export type ManagementReply = {
  answer: string;
  response_mode: 'provider' | 'grounded_fallback';
  provider_status: 'configured' | 'unconfigured' | 'unavailable' | 'blocked';
  tools_used: string[];
  records: AgentRecord[];
  total_records: number;
};
export function checkedManagementReply(raw: unknown): ManagementReply {
  function fail(): never {
    throw new TypeError('The management agent returned an invalid response.');
  }
  if (
    !isRecord(raw) ||
    !isString(raw.answer) ||
    !raw.answer.trim() ||
    raw.answer.length > 2000 ||
    !['provider', 'grounded_fallback'].includes(raw.response_mode as string) ||
    !['configured', 'unconfigured', 'unavailable', 'blocked'].includes(
      raw.provider_status as string
    ) ||
    !Array.isArray(raw.tools_used) ||
    raw.tools_used.length > 1 ||
    !raw.tools_used.every(tool =>
      ['inventory_alerts', 'list_orders', 'support_queue'].includes(tool)
    ) ||
    !Array.isArray(raw.records) ||
    raw.records.length > 10 ||
    !isNonnegativeInteger(raw.total_records) ||
    raw.records.length > raw.total_records
  ) {
    fail();
  }
  for (const item of raw.records) {
    if (
      !isRecord(item) ||
      !isString(item.title) ||
      !isString(item.detail) ||
      !isString(item.href) ||
      !/^\/manager\/(?:inventory\?variant_id=[1-9]\d*|orders\/[1-9]\d*|support\?ticket_id=[1-9]\d*)$/.test(
        item.href
      )
    ) {
      fail();
    }
  }
  return raw as ManagementReply;
}
export function createManagementAgentClient(request: SupportRequest, supportOnly = false) {
  return async (message: string): Promise<ManagementReply> => {
    const normalized = message.trim();
    if (normalized.length < 3 || normalized.length > 1200) {
      throw new TypeError('Enter a question between 3 and 1,200 characters.');
    }
    const result = checkedManagementReply(
      await request(supportOnly ? '/admin/assistant/support-message' : '/admin/assistant/message', {
        method: 'POST',
        body: { message: normalized },
      })
    );
    if (
      supportOnly &&
      (result.tools_used.some(tool => tool !== 'support_queue') ||
        result.records.some(record => !record.href.startsWith('/manager/support?ticket_id=')))
    ) {
      throw new TypeError('The support agent returned records outside its scope.');
    }
    return result;
  };
}
