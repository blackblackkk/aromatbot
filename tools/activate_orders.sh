#!/bin/bash
set -eu
cd "$(dirname "$0")/.."
work=$(systemctl show aromatbot -p WorkingDirectory --value)
case "$(realpath "$work")/" in "$PWD/"*) ;; *) echo "Проверьте каталог службы aromatbot"; exit 1;; esac
python3 -m py_compile bot/site_orders.py bot/website.py bot/promotion.py bot/main.py bot/api.py
systemctl restart aromatbot
for i in {1..25}; do
  sleep 1
  status=$(curl -fsS --max-time 3 http://127.0.0.1:8080/api/site/status 2>/dev/null || true)
  if [[ "$status" == *'"fullBottleRequired": true'* ]]; then
    if [[ "$status" != *'"ordersConfigured": true'* ]]; then
      echo 'Не задан чат заказов. В нужной группе отправьте /myid и укажите ID чата в ORDERS_CHAT_ID в bot/.env. Затем повторите bash tools/activate_orders.sh.'
      exit 1
    fi
    echo 'Промокод 2027 действует только с полноразмерным флаконом, чат заказов задан. Проверьте доставку контрольным заказом.'
    exit 0
  fi
done
echo 'Обработчик не запустился. Проверьте состояние службы aromatbot.'
exit 1
