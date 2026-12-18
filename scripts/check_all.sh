#!/bin/bash
# Everything except the layout, in about three minutes on a 16-core machine. Exit code 0 means every check passed.
cd "$(dirname "$0")/.."; . scripts/env.sh; rc=0
scripts/lint.sh 2>&1 | tail -n 1 | grep -x "lint clean" || rc=1
python formal/run.py || rc=1
python test/cosim/cosim.py ${SEEDS:-400} 4000 || rc=1
export LIMIT=${LIMIT:-300}
test/run.sh test_host test_board test_eth:rewrite test_eth:stress test_eth:tail test_eth:tail_delay test_eth:port test_proto:uart test_proto:spi_modes test_proto:spi_target || rc=1
test/run.sh test_proto:i2c_controller test_proto:i2c_target test_proto:modbus test_more:usb_ls test_more:can test_more:jtag test_more:swd test_more:onewire test_more:ws2812 test_more:uart_lane test_more:flags test_more:gaps || rc=1
test/run.sh test_heldout:dht22 test_heldout:hd44780 test_heldout:lin test_heldout:midi test_heldout:nec test_heldout:rc5 test_heldout:ps2 test_heldout:wiegand || rc=1
[ $rc = 0 ] && echo "ALL CHECKS PASSED" || echo "SOMETHING FAILED"; exit $rc
