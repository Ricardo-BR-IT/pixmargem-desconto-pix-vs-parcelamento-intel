from __future__ import annotations
import pytest
from handler import (
    execute_action,
    handle_webhook,
    validate_cnpj_cpf,
    _to_dec,
    calculate_dynamic_pix_discount,
    audit_gateway_fee_margin,
    sync_sku_checkout_prices
)


def test_calculate_dynamic_pix_discount_default_payload():
    """Test 1: Primary action with default sample payload verifying exact numeric/dict invariants."""
    payload = {
        "store_id": "982341",
        "sku": "CAMISA-LINHO-BRANCA-G",
        "base_price_brl": 249.9,
        "cost_price_brl": 85.0,
        "gateway_fee_pix_percent": 0.99,
        "gateway_fee_credit_12x_percent": 14.85,
        "max_discount_pix_percent": 8.5,
        "enforce_minimum_margin_percent": 25.0
    }
    
    result = execute_action("calculate_dynamic_pix_discount", payload, {})
    
    assert isinstance(result, dict)
    assert result["sku"] == "CAMISA-LINHO-BRANCA-G"
    assert result["store_id"] == "982341"
    assert result["base_price_brl"] == 249.90
    assert result["cost_price_brl"] == 85.00
    assert "optimized_pix_price_brl" in result
    assert "applied_pix_discount_percent" in result
    assert "credit_card_12x_net_profit_brl" in result
    assert "optimized_pix_net_profit_brl" in result
    assert "credit_card_margin_percent" in result
    assert "optimized_pix_margin_percent" in result
    assert result["minimum_margin_enforced"] == 25.0
    assert result["margin_compliance_status"] in ["APPROVED", "WARNING_MARGIN_SUB_OPTIMAL"]
    assert "calculated_at" in result


def test_secondary_actions_edge_cases():
    """Test 2: Secondary actions (audit_gateway_fee_margin and sync_sku_checkout_prices) with B2B edge-case values."""
    audit_payload = {
        "store_id": "554433",
        "base_price_brl": 1500.00,
        "cost_price_brl": 400.00,
        "gateway_fee_credit_12x_percent": 12.50,
        "monthly_orders_sample": 250
    }
    audit_result = execute_action("audit_gateway_fee_margin", audit_payload, {})
    
    assert audit_result["store_id"] == "554433"
    assert audit_result["audit_sample_orders"] == 250
    assert audit_result["gross_volume_brl"] == 375000.00
    assert audit_result["total_gateway_fees_brl"] == 46875.00
    assert audit_result["total_cost_goods_brl"] == 100000.00
    assert audit_result["net_payout_brl"] == 228125.00
    assert audit_result["effective_gateway_drag_percent"] == 12.50
    assert audit_result["audit_status"] == "PASSED_FEE_CONVERGENCE"

    sync_payload = {
        "store_id": "112233",
        "sku": "SAPATO-SOCIAL-42",
        "base_price_brl": 399.90,
        "cost_price_brl": 120.00
    }
    tenant_ctx = {"access_token": None}  # Offline mode test
    sync_result = execute_action("sync_sku_checkout_prices", sync_payload, tenant_ctx)

    assert sync_result["action"] == "sync_sku_checkout_prices"
    assert sync_result["store_id"] == "112233"
    assert sync_result["sku"] == "SAPATO-SOCIAL-42"
    assert sync_result["remote_api_status"] == "OFFLINE_TEST_MODE"
    assert sync_result["sync_success"] is True
    assert isinstance(sync_result["sync_payload_dispatched"], dict)


def test_handle_webhook_order_paid():
    """Test 3: handle_webhook with a realistic nuvemshop webhook event payload verifying handled is True."""
    webhook_payload = {
        "store_id": "982341",
        "order_id": "ORD-998877",
        "sku": "CAMISA-LINHO-BRANCA-G",
        "total": 249.90
    }
    
    response = handle_webhook("order/paid", webhook_payload, {"store_id": "982341"})
    
    assert response["handled"] is True
    assert response["event_type"] == "order/paid"
    assert response["store_id"] == "982341"
    assert "processed_at" in response
    assert isinstance(response["domain_output"], dict)
    assert response["domain_output"]["sku"] == "CAMISA-LINHO-BRANCA-G"


def test_boundary_zero_invalid_resilience():
    """Test 4: Boundary, zero, and invalid value resilience across functions and helpers."""
    # Test _to_dec with invalid or extreme inputs
    assert _to_dec(None) == 0.00
    assert _to_dec("invalid_string") == 0.00
    assert _to_dec(float('nan')) == 0.00
    assert _to_dec(float('inf')) == 0.00

    # Test CNPJ/CPF validator with invalid formats
    assert validate_cnpj_cpf("12345678901") is False
    assert validate_cnpj_cpf("00000000000000") is False
    assert validate_cnpj_cpf("abc") is False

    # Test execute_action with zero/negative base price resilience
    zero_price_payload = {
        "base_price_brl": 0,
        "cost_price_brl": -10.0
    }
    res = execute_action("calculate_dynamic_pix_discount", zero_price_payload, {})
    assert res["base_price_brl"] > 0
    assert isinstance(res["optimized_pix_price_brl"], float)

    # Test invalid action fallback
    fallback_res = execute_action("unknown_custom_action", {"base_price_brl": 100.0}, {})
    assert fallback_res["fallback_action_triggered"] == "unknown_custom_action"

    # Test execute_action invalid payload type raising ValueError
    try:
        execute_action("calculate_dynamic_pix_discount", "not_a_dict", {})
        assert False, "Expected ValueError"
    except ValueError as e:
        assert "Payload must be a valid dictionary" in str(e)