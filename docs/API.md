# API reference

Static index of literal endpoint decorators and router prefixes under `backend/app/api/`, using
default `/api/v1` prefix. Router registration: `backend/app/api/router.py`. Inspect endpoint
dependencies and `backend/app/schemas/` for exact permissions and request/response shapes; use live
OpenAPI when docs are enabled. This is not runtime verification.

The support agent adds `POST /api/v1/admin/assistant/support-message`, protected by
`assistant.support.use`. It reads the support queue only. The management-agent endpoint retains
`assistant.manager.use` and its separate management tool permissions. Account, session, staff, and
audit screens use the existing endpoints listed below.

| Module                    | Method | Default path                                                            | Handler                                  |
| ------------------------- | ------ | ----------------------------------------------------------------------- | ---------------------------------------- |
| `authentication.py`       | POST   | `/api/v1/auth/customer/register`                                        | `register_customer`                      |
| `authentication.py`       | POST   | `/api/v1/auth/email/verify`                                             | `verify_customer_email`                  |
| `authentication.py`       | POST   | `/api/v1/auth/email/resend-verification`                                | `resend_customer_email_verification`     |
| `authentication.py`       | POST   | `/api/v1/auth/password/forgot`                                          | `forgot_password`                        |
| `authentication.py`       | POST   | `/api/v1/auth/password/reset`                                           | `reset_password`                         |
| `authentication.py`       | POST   | `/api/v1/auth/staff/invitation/accept`                                  | `accept_staff_invitation`                |
| `authentication.py`       | POST   | `/api/v1/auth/customer/login`                                           | `customer_login`                         |
| `authentication.py`       | POST   | `/api/v1/auth/staff/login`                                              | `staff_login`                            |
| `authentication.py`       | POST   | `/api/v1/auth/refresh`                                                  | `refresh_session`                        |
| `authentication.py`       | GET    | `/api/v1/auth/permissions`                                              | `current_permissions`                    |
| `authentication.py`       | GET    | `/api/v1/auth/me`                                                       | `current_account`                        |
| `authentication.py`       | POST   | `/api/v1/auth/logout`                                                   | `logout_current_session`                 |
| `authentication.py`       | POST   | `/api/v1/auth/logout-all`                                               | `logout_all_sessions`                    |
| `authentication_audit.py` | GET    | `/api/v1/admin/auth-events`                                             | `list_authentication_events`             |
| `catalog.py`              | GET    | `/api/v1/categories`                                                    | `list_categories`                        |
| `catalog.py`              | GET    | `/api/v1/categories/{slug}`                                             | `get_category`                           |
| `catalog.py`              | GET    | `/api/v1/products`                                                      | `list_products`                          |
| `catalog.py`              | GET    | `/api/v1/products/{slug}`                                               | `get_product`                            |
| `catalog_admin.py`        | GET    | `/api/v1/admin/catalog/categories`                                      | `list_admin_categories`                  |
| `catalog_admin.py`        | GET    | `/api/v1/admin/catalog/categories/{category_id}`                        | `get_admin_category`                     |
| `catalog_admin.py`        | POST   | `/api/v1/admin/catalog/categories`                                      | `create_admin_category`                  |
| `catalog_admin.py`        | PATCH  | `/api/v1/admin/catalog/categories/{category_id}`                        | `update_admin_category`                  |
| `catalog_admin_images.py` | GET    | `/api/v1/admin/catalog/products/{product_id}/images`                    | `list_images`                            |
| `catalog_admin_images.py` | POST   | `/api/v1/admin/catalog/products/{product_id}/images`                    | `upload_image`                           |
| `catalog_admin_images.py` | PATCH  | `/api/v1/admin/catalog/products/{product_id}/images/{image_id}`         | `patch_image`                            |
| `catalog_admin_images.py` | DELETE | `/api/v1/admin/catalog/products/{product_id}/images/{image_id}`         | `delete_image`                           |
| `catalog_admin_images.py` | GET    | `/api/v1/admin/catalog/products/{product_id}/images/{image_id}/content` | `admin_image_content`                    |
| `catalog_admin_images.py` | GET    | `/api/v1/media/product-images/{image_id}`                               | `public_image_content`                   |
| `catalog_admin.py`        | GET    | `/api/v1/admin/catalog/products`                                        | `list_admin_products`                    |
| `catalog_admin.py`        | GET    | `/api/v1/admin/catalog/products/{product_id}`                           | `get_admin_product`                      |
| `catalog_admin.py`        | POST   | `/api/v1/admin/catalog/products`                                        | `create_admin_product`                   |
| `catalog_admin.py`        | PATCH  | `/api/v1/admin/catalog/products/{product_id}`                           | `update_admin_product`                   |
| `catalog_admin.py`        | PATCH  | `/api/v1/admin/catalog/products/{product_id}/availability`              | `update_admin_product_availability`      |
| `catalog_admin.py`        | GET    | `/api/v1/admin/catalog/products/{product_id}/variants`                  | `list_variants`                          |
| `catalog_admin.py`        | GET    | `/api/v1/admin/catalog/products/{product_id}/variants/{variant_id}`     | `get_variant`                            |
| `catalog_admin.py`        | POST   | `/api/v1/admin/catalog/products/{product_id}/variants`                  | `create_variant`                         |
| `catalog_admin.py`        | PATCH  | `/api/v1/admin/catalog/products/{product_id}/variants/{variant_id}`     | `update_variant`                         |
| `orders.py`               | POST   | `/api/v1/customers/me/checkout`                                         | `checkout_cod`                           |
| `customer_account.py`     | GET    | `/api/v1/customers/me`                                                  | `get_my_customer_profile`                |
| `customer_account.py`     | PATCH  | `/api/v1/customers/me`                                                  | `update_my_customer_profile`             |
| `customer_account.py`     | POST   | `/api/v1/customers/me/email-change`                                     | `request_my_email_change`                |
| `customer_account.py`     | POST   | `/api/v1/customers/me/email-change/verify`                              | `verify_my_email_change`                 |
| `customer_addresses.py`   | GET    | `/api/v1/customers/me/addresses`                                        | `list_my_addresses`                      |
| `customer_addresses.py`   | POST   | `/api/v1/customers/me/addresses/serviceability`                         | `check_draft_address_serviceability`     |
| `customer_addresses.py`   | GET    | `/api/v1/customers/me/addresses/{address_id}/serviceability`            | `check_saved_address_serviceability`     |
| `customer_addresses.py`   | GET    | `/api/v1/customers/me/addresses/{address_id}`                           | `get_my_address`                         |
| `customer_addresses.py`   | POST   | `/api/v1/customers/me/addresses`                                        | `create_my_address`                      |
| `customer_addresses.py`   | PATCH  | `/api/v1/customers/me/addresses/{address_id}`                           | `update_my_address`                      |
| `customer_addresses.py`   | DELETE | `/api/v1/customers/me/addresses/{address_id}`                           | `delete_my_address`                      |
| `customer_addresses.py`   | PUT    | `/api/v1/customers/me/addresses/{address_id}/default`                   | `select_my_default_address`              |
| `customer_assistant.py`   | POST   | `/api/v1/customers/me/assistant/message`                                | `send_customer_assistant_message`        |
| `customer_assistant.py`   | GET    | `/api/v1/customers/me/assistant/conversations`                          | `list_customer_assistant_conversations`  |
| `customer_assistant.py`   | GET    | `/api/v1/customers/me/assistant/conversations/{conversation_id}`        | `get_customer_assistant_conversation`    |
| `customer_assistant.py`   | DELETE | `/api/v1/customers/me/assistant/conversations/{conversation_id}`        | `delete_customer_assistant_conversation` |
| `customer_cart.py`        | GET    | `/api/v1/customers/me/cart`                                             | `get_my_cart`                            |
| `customer_cart.py`        | GET    | `/api/v1/customers/me/cart/quote`                                       | `get_my_cart_quote`                      |
| `customer_cart.py`        | GET    | `/api/v1/customers/me/cart/delivery-quote`                              | `get_my_cart_delivery_quote`             |
| `customer_cart.py`        | PUT    | `/api/v1/customers/me/cart/items/{variant_id}`                          | `upsert_my_cart_item`                    |
| `customer_cart.py`        | DELETE | `/api/v1/customers/me/cart/items/{variant_id}`                          | `delete_my_cart_item`                    |
| `customer_cart.py`        | DELETE | `/api/v1/customers/me/cart/items`                                       | `clear_my_cart`                          |
| `orders.py`               | GET    | `/api/v1/admin/delivery/zones`                                          | `list_delivery_zones`                    |
| `orders.py`               | PATCH  | `/api/v1/admin/delivery/zones/{zone_id}`                                | `update_delivery_zone`                   |
| `orders.py`               | GET    | `/api/v1/admin/delivery/orders`                                         | `list_delivery_queue`                    |
| `orders.py`               | PATCH  | `/api/v1/admin/delivery/orders/{order_id}/status`                       | `update_delivery_order_status`           |
| `health.py`               | GET    | `/api/v1/health/live`                                                   | `liveness`                               |
| `health.py`               | GET    | `/api/v1/health/ready`                                                  | `readiness`                              |
| `inventory_reporting.py`  | POST   | `/api/v1/admin/inventory/batches/{batch_id}/adjustments`                | `adjust_stock`                           |
| `inventory_reporting.py`  | PATCH  | `/api/v1/admin/inventory/batches/{batch_id}/status`                     | `change_batch_status`                    |
| `inventory_reporting.py`  | POST   | `/api/v1/admin/inventory/variants/{variant_id}/batches`                 | `receive_stock`                          |
| `inventory_reporting.py`  | GET    | `/api/v1/admin/inventory/variants/{variant_id}/availability`            | `get_availability`                       |
| `inventory_reporting.py`  | GET    | `/api/v1/admin/inventory/variants/{variant_id}/batches`                 | `list_batches`                           |
| `inventory_reporting.py`  | GET    | `/api/v1/admin/inventory/batches/{batch_id}`                            | `get_batch`                              |
| `inventory_reporting.py`  | GET    | `/api/v1/admin/inventory/movements`                                     | `list_movements`                         |
| `inventory_reporting.py`  | GET    | `/api/v1/admin/inventory/alerts`                                        | `list_alerts`                            |
| `inventory_reporting.py`  | GET    | `/api/v1/admin/inventory/reconciliation`                                | `reconciliation`                         |
| `orders.py`               | GET    | `/api/v1/customers/me/orders`                                           | `list_my_orders`                         |
| `orders.py`               | GET    | `/api/v1/customers/me/orders/{order_id}`                                | `get_my_order`                           |
| `orders.py`               | GET    | `/api/v1/customers/me/orders/{order_id}/tracking`                       | `get_my_order_tracking`                  |
| `orders.py`               | POST   | `/api/v1/customers/me/orders/{order_id}/cancel`                         | `cancel_my_order`                        |
| `orders.py`               | GET    | `/api/v1/admin/orders`                                                  | `list_admin_orders`                      |
| `orders.py`               | GET    | `/api/v1/admin/orders/{order_id}`                                       | `get_admin_order`                        |
| `orders.py`               | PATCH  | `/api/v1/admin/orders/{order_id}/status`                                | `update_admin_order_status`              |
| `orders.py`               | POST   | `/api/v1/admin/orders/{order_id}/cancel`                                | `cancel_admin_order`                     |
| `session_management.py`   | GET    | `/api/v1/auth/sessions`                                                 | `list_my_sessions`                       |
| `session_management.py`   | POST   | `/api/v1/auth/sessions/revoke-others`                                   | `revoke_other_sessions`                  |
| `session_management.py`   | DELETE | `/api/v1/auth/sessions/{session_id}`                                    | `revoke_one_session`                     |
| `staff.py`                | GET    | `/api/v1/admin/staff`                                                   | `list_staff`                             |
| `staff.py`                | POST   | `/api/v1/admin/staff`                                                   | `create_staff`                           |
| `staff.py`                | PATCH  | `/api/v1/admin/staff/{staff_id}/role`                                   | `update_staff_role`                      |
| `staff.py`                | PATCH  | `/api/v1/admin/staff/{staff_id}/status`                                 | `update_staff_status`                    |
| `staff.py`                | POST   | `/api/v1/admin/staff/{staff_id}/resend-invitation`                      | `resend_staff_invitation`                |
| `support.py`              | GET    | `/api/v1/customers/me/support`                                          | `my_support`                             |
| `support.py`              | POST   | `/api/v1/customers/me/support`                                          | `create_support`                         |
| `support.py`              | GET    | `/api/v1/customers/me/support/{ticket_id}`                              | `my_support_detail`                      |
| `support.py`              | POST   | `/api/v1/customers/me/support/{ticket_id}/messages`                     | `customer_reply`                         |
| `support.py`              | GET    | `/api/v1/admin/support`                                                 | `support_queue`                          |
| `support.py`              | GET    | `/api/v1/admin/support/{ticket_id}`                                     | `support_detail`                         |
| `support.py`              | POST   | `/api/v1/admin/support/{ticket_id}/messages`                            | `staff_reply`                            |
| `support.py`              | PATCH  | `/api/v1/admin/support/{ticket_id}`                                     | `update_support`                         |
| `support.py`              | GET    | `/api/v1/admin/knowledge`                                               | `list_articles`                          |
| `support.py`              | POST   | `/api/v1/admin/knowledge`                                               | `create_article`                         |
| `support.py`              | PUT    | `/api/v1/admin/knowledge/{article_id}`                                  | `update_article`                         |
| `management_assistant.py` | POST   | `/api/v1/admin/assistant/message`                                       | `management_agent_message`               |
| `management_assistant.py` | POST   | `/api/v1/admin/assistant/support-message`                               | `support_agent_message`                  |

The customer assistant response includes an additive `tools_used` field. The management and support
agents return `answer`, generation status, `tools_used`, bounded `records`, and `total_records`.
Record links refer to existing management screens. Support detail returns the latest 100 visible
messages and their total count. Staff notes are excluded from customer responses. The registered API
contains 85 paths and 104 operations after this extension.
