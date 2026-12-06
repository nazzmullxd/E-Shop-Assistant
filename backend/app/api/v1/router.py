"""Version 1 API router."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    authentication,
    authentication_audit,
    catalog,
    catalog_admin_categories,
    catalog_admin_products,
    catalog_admin_images,
    catalog_admin_variants,
    inventory_reporting,
    customer_account,
    customer_addresses,
    customer_cart,
    orders,
    customer_assistant,
    health,
    session_management,
    staff,
    support,
    management_assistant,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router, tags=["Health"])
api_v1_router.include_router(authentication.router, tags=["Authentication"])
api_v1_router.include_router(session_management.router, tags=["Session Management"])
api_v1_router.include_router(authentication_audit.router, tags=["Authentication Audit"])
api_v1_router.include_router(catalog.router, tags=["Catalog"])
api_v1_router.include_router(catalog_admin_categories.router, tags=["Catalog Administration"])
api_v1_router.include_router(catalog_admin_products.router, tags=["Catalog Administration"])
api_v1_router.include_router(catalog_admin_variants.router, tags=["Catalog Administration"])
api_v1_router.include_router(catalog_admin_images.router, tags=["Catalog Administration"])
api_v1_router.include_router(catalog_admin_images.public_router, tags=["Catalog Media"])
api_v1_router.include_router(inventory_reporting.router)
api_v1_router.include_router(customer_account.router, tags=["Customer Account"])
api_v1_router.include_router(customer_addresses.router, tags=["Customer Addresses"])
api_v1_router.include_router(customer_cart.router, tags=["Customer Cart"])
api_v1_router.include_router(orders.checkout_router, tags=["Checkout"])
api_v1_router.include_router(orders.customer_router, tags=["Customer Orders"])
api_v1_router.include_router(orders.admin_router, tags=["Order Administration"])
api_v1_router.include_router(orders.delivery_router, tags=["Delivery Management"])
api_v1_router.include_router(customer_assistant.router, tags=["Customer AI Assistant"])
api_v1_router.include_router(staff.router, tags=["Staff Administration"])
api_v1_router.include_router(support.customer_router, tags=["Customer Support"])
api_v1_router.include_router(support.staff_router, tags=["Support Administration"])
api_v1_router.include_router(support.knowledge_router, tags=["Knowledge Administration"])
api_v1_router.include_router(management_assistant.router, tags=["Management AI Agent"])
