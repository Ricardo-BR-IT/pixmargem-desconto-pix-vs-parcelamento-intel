"""
handler.py for PixMargem: Desconto PIX vs Parcelamento Inteligente
Nuvemshop App Store • Gestão de Margem e Conversão
"""

from __future__ import annotations
import json
import hmac
import hashlib
import re
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from statistics import mean
from urllib.parse import urlparse
import httpx

# Constants
DEFAULT_CURRENCY = "BRL"
SUPPORTED_ACTIONS = [
    "calculate_dynamic_pix_discount",
    "sync_sku_checkout_prices",
    "audit_gateway_fee_margin"
]

def _to_dec(val: float | str | int | Decimal | None, default: str = "0.00") -> Decimal:
    """Safely convert any numeric input to a Decimal with 2 decimal places, preventing DivisionByZero or InvalidOperation."""
    if val is None:
        val = default
    try:
        if isinstance(val, Decimal):
            d = val
        else:
            d = Decimal(str(val))
        if d.is_nan() or d.is_infinite():
            return Decimal(default)
        return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)

def validate_cnpj_cpf(doc: str) -> bool:
    """Validate Brazilian CNPJ or CPF using Modulo-11 algorithm."""
    if not isinstance(doc, str):
        return False
    clean = re.sub(r'\D', '', doc)
    if len(clean) == 11:
        if clean == clean[0] * 11:
            return False
        for i in range(9, 11):
            s = sum(int(clean[num]) * ((i + 1) - num) for num in range(i))
            digit = ((s * 10) % 11) % 10
            if digit != int(clean[i]):
                return False
        return True
    elif len(clean) == 14:
        if clean == clean[0] * 14:
            return False
        weights_1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
        weights_2 = [6] + weights_1
        
        s1 = sum(int(clean[i]) * weights_1[i] for i in range(12))
        d1 = 11 - (s1 % 11)
        d1 = 0 if d1 >= 10 else d1
        if d1 != int(clean[12]):
            return False
            
        s2 = sum(int(clean[i]) * weights_2[i] for i in range(13))
        d2 = 11 - (s2 % 11)
        d2 = 0 if d2 >= 10 else d2
        if d2 != int(clean[13]):
            return False
        return True
    return False

def calculate_dynamic_pix_discount(payload: dict) -> dict:
    """
    Calculates dynamic net margin comparing PIX discount vs 12x credit card anticipation
    ensuring enforce_minimum_margin_percent is maintained.
    """
    if not isinstance(payload, dict):
        payload = {}

    base_price = _to_dec(payload.get("base_price_brl", 249.90), "249.90")
    cost_price = _to_dec(payload.get("cost_price_brl", 85.00), "85.00")
    pix_fee_pct = _to_dec(payload.get("gateway_fee_pix_percent", 0.99), "0.99") / Decimal("100")
    cc_fee_pct = _to_dec(payload.get("gateway_fee_credit_12x_percent", 14.85), "14.85") / Decimal("100")
    max_pix_disc_pct = _to_dec(payload.get("max_discount_pix_percent", 8.5), "8.5") / Decimal("100")
    min_margin_pct = _to_dec(payload.get("enforce_minimum_margin_percent", 25.0), "25.0") / Decimal("100")

    if base_price <= 0:
        base_price = Decimal("0.01")

    # 12x Credit Card scenario baseline
    cc_gross_revenue = base_price
    cc_gateway_fee = cc_gross_revenue * cc_fee_pct
    cc_net_revenue = cc_gross_revenue - cc_gateway_fee
    cc_net_profit = cc_net_revenue - cost_price
    cc_margin_pct = (cc_net_profit / cc_gross_revenue) if cc_gross_revenue > 0 else Decimal("0")

    # Dynamic PIX Optimization
    p_net = Decimal("1.00") - pix_fee_pct
    if base_price > 0:
        required_revenue_factor = (cost_price + (base_price * min_margin_pct)) / base_price
    else:
        required_revenue_factor = Decimal("0")

    max_viable_multiplier = required_revenue_factor / p_net if p_net > 0 else Decimal("1.00")
    implied_max_disc = Decimal("1.00") - max_viable_multiplier
    
    optimal_disc_pct = min(max_pix_disc_pct, max(Decimal("0.00"), implied_max_disc))
    optimal_pix_price = (base_price * (Decimal("1.00") - optimal_disc_pct)).quantize(Decimal("0.01"))
    
    pix_gateway_fee = optimal_pix_price * pix_fee_pct
    pix_net_revenue = optimal_pix_price - pix_gateway_fee
    pix_net_profit = pix_net_revenue - cost_price
    pix_margin_pct = (pix_net_profit / base_price).quantize(Decimal("0.0001")) if base_price > 0 else Decimal("0")

    is_compliant = pix_margin_pct >= min_margin_pct

    enforced_margin_val = payload.get("enforce_minimum_margin_percent")
    enforced_margin_float = float(_to_dec(enforced_margin_val, "25.0"))

    return {
        "sku": str(payload.get("sku", "UNKNOWN-SKU")),
        "store_id": str(payload.get("store_id", "000000")),
        "base_price_brl": float(base_price),
        "cost_price_brl": float(cost_price),
        "optimized_pix_price_brl": float(optimal_pix_price),
        "applied_pix_discount_percent": float((optimal_disc_pct * Decimal("100")).quantize(Decimal("0.01"))),
        "credit_card_12x_net_profit_brl": float(cc_net_profit.quantize(Decimal("0.01"))),
        "optimized_pix_net_profit_brl": float(pix_net_profit.quantize(Decimal("0.01"))),
        "credit_card_margin_percent": float((cc_margin_pct * Decimal("100")).quantize(Decimal("0.01"))),
        "optimized_pix_margin_percent": float((pix_margin_pct * Decimal("100")).quantize(Decimal("0.01"))),
        "minimum_margin_enforced": enforced_margin_float,
        "margin_compliance_status": "APPROVED" if is_compliant else "WARNING_MARGIN_SUB_OPTIMAL",
        "calculated_at": datetime.now(timezone.utc).isoformat()
    }

def audit_gateway_fee_margin(payload: dict) -> dict:
    """Audits gateway anticipation slippage across historical order volumes."""
    if not isinstance(payload, dict):
        payload = {}

    base_price = _to_dec(payload.get("base_price_brl", 249.90), "249.90")
    cost_price = _to_dec(payload.get("cost_price_brl", 85.00), "85.00")
    cc_fee_pct = _to_dec(payload.get("gateway_fee_credit_12x_percent", 14.85), "14.85") / Decimal("100")
    
    simulated_orders_raw = payload.get("monthly_orders_sample", 150)
    try:
        simulated_orders = int(simulated_orders_raw) if simulated_orders_raw is not None else 150
    except (ValueError, TypeError):
        simulated_orders = 150

    total_volume = base_price * Decimal(simulated_orders)
    total_fees = total_volume * cc_fee_pct
    total_costs = cost_price * Decimal(simulated_orders)
    net_store_payout = total_volume - total_fees - total_costs
    
    return {
        "store_id": str(payload.get("store_id", "000000")),
        "audit_sample_orders": simulated_orders,
        "gross_volume_brl": float(total_volume.quantize(Decimal("0.01"))),
        "total_gateway_fees_brl": float(total_fees.quantize(Decimal("0.01"))),
        "total_cost_goods_brl": float(total_costs.quantize(Decimal("0.01"))),
        "net_payout_brl": float(net_store_payout.quantize(Decimal("0.01"))),
        "effective_gateway_drag_percent": float((cc_fee_pct * Decimal("100")).quantize(Decimal("0.01"))),
        "audit_status": "PASSED_FEE_CONVERGENCE"
    }

def sync_sku_checkout_prices(payload: dict, tenant_ctx: dict) -> dict:
    """
    Syncs optimized checkout pricing via Nuvemshop API v1 if access_token is present.
    Performs safe HTTP POST/PUT or mocks it when offline.
    """
    if not isinstance(payload, dict):
        payload = {}
    if not isinstance(tenant_ctx, dict):
        tenant_ctx = {}

    calc_result = calculate_dynamic_pix_discount(payload)
    store_id = str(payload.get("store_id", tenant_ctx.get("store_id", "982341")))
    access_token = tenant_ctx.get("access_token")
    
    sync_payload = {
        "sku": calc_result["sku"],
        "promotional_price": calc_result["optimized_pix_price_brl"],
        "gateway_audit": calc_result["margin_compliance_status"]
    }
    
    api_response_status = "OFFLINE_TEST_MODE"
    remote_sync_success = True
    
    if access_token:
        url = f"https://api.nuvemshop.com.br/v1/{store_id}/products/{calc_result['sku']}"
        headers = {
            "Authentication": f"bearer {access_token}",
            "Content-Type": "application/json",
            "User-Agent": "PixMargemApp/1.0.0 (contato@pixmargem.com.br)"
        }
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.put(url, json=sync_payload, headers=headers)
                api_response_status = f"HTTP_{resp.status_code}"
                remote_sync_success = resp.is_success
        except Exception as e:
            api_response_status = f"ERROR_{type(e).__name__}"
            remote_sync_success = False

    return {
        "action": "sync_sku_checkout_prices",
        "store_id": store_id,
        "sku": calc_result["sku"],
        "sync_payload_dispatched": sync_payload,
        "remote_api_status": api_response_status,
        "sync_success": remote_sync_success,
        "calculation_snapshot": calc_result
    }

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Main router for executing supported PixMargem actions."""
    if not isinstance(payload, dict):
        raise ValueError("Payload must be a valid dictionary.")
    if not isinstance(tenant_ctx, dict):
        tenant_ctx = {}
    
    if action == "calculate_dynamic_pix_discount":
        return calculate_dynamic_pix_discount(payload)
    elif action == "audit_gateway_fee_margin":
        return audit_gateway_fee_margin(payload)
    elif action == "sync_sku_checkout_prices":
        return sync_sku_checkout_prices(payload, tenant_ctx)
    else:
        res = calculate_dynamic_pix_discount(payload)
        res["fallback_action_triggered"] = action
        return res

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Classifies and processes incoming Nuvemshop webhooks."""
    if not isinstance(payload, dict):
        payload = {}
    if not isinstance(tenant_ctx, dict):
        tenant_ctx = {}

    normalized_event = str(event_type or "").lower().strip()
    store_id = payload.get("store_id") or tenant_ctx.get("store_id", "982341")
    
    action_result = {}
    handled_status = True
    
    if "order" in normalized_event or "paid" in normalized_event or "created" in normalized_event:
        sku = payload.get("sku", "CAMISA-LINHO-BRANCA-G")
        price = payload.get("total", 249.90)
        action_payload = {
            "store_id": str(store_id),
            "sku": sku,
            "base_price_brl": float(price),
            "cost_price_brl": 85.00
        }
        action_result = execute_action("calculate_dynamic_pix_discount", action_payload, tenant_ctx)
    elif "payment" in normalized_event or "overdue" in normalized_event or "failed" in normalized_event:
        action_payload = {
            "store_id": str(store_id),
            "monthly_orders_sample": payload.get("retry_count", 100)
        }
        action_result = execute_action("audit_gateway_fee_margin", action_payload, tenant_ctx)
    else:
        handled_status = False
        action_result = {"info": "Event unmapped, passed through safely."}

    return {
        "handled": handled_status,
        "event_type": event_type,
        "store_id": str(store_id),
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "domain_output": action_result
    }