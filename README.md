# PixMargem: Desconto PIX vs Parcelamento Inteligente (NUVEMSHOP)

Calcula dinamicamente a margem líquida por SKU considerando o desconto progressivo via PIX versus o custo de antecipação de recebíveis do cartão parcelado, injetando preços otimizados via API v1 da Nuvemshop sem corroer o lucro.

- **Live Cloud Console & OAuth Install:** https://www.cronorio.com.br/platform-hub/apps/nuvemshop/pixmargem-desconto-pix-vs-parcelamento-intel
- **REST Execution Endpoint:** `https://www.cronorio.com.br/platform-hub/api/nuvemshop/pixmargem-desconto-pix-vs-parcelamento-intel/execute`
- **Webhook Receiver:** `https://www.cronorio.com.br/platform-hub/webhooks/nuvemshop/pixmargem-desconto-pix-vs-parcelamento-intel`
- **Commercial License (Stripe / PIX):** https://www.cronorio.com.br/venture-studio/apps/pixmargem-desconto-pix-vs-parcelamento-intel/checkout.php?plan=Pro&amount=79

## Run Tests Locally
```bash
pytest test_handler.py -v
```
