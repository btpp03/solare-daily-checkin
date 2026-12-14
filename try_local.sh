#!/bin/bash
cd /root/solare/checkin
export SOLARE_LOGIN=btpp03@gmail.com
export SOLARE_PASSWORD='Hlm@0649'
export NONE_CAP_KEY='nc_live_Lbf_m7hrkP1pqwLom6vAVrRhgJSjY5S7'
python3 solare_checkin.py --solve-only 2>&1 | tail -6
