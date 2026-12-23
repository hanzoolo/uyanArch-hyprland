#!/bin/bash

nbfc set --fan 0 --speed 20
nbfc set --fan 1 --speed 20
echo "20%" > $HOME/.cache/fanmode
