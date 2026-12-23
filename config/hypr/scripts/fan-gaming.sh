#!/bin/bash

nbfc set --fan 0 --speed 100
nbfc set --fan 1 --speed 100
echo "100%" > $HOME/.cache/fanmode
