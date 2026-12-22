## Known hard case: the BGA on a CPU

pcbroute at commit `7f08f70` does not finish this board in 20 minutes on a laptop CPU: see "Last result" above. 39 of
the 40 open connections have the reason "not finished in the time limit". The folder has no routed copy for that
reason. Try a longer budget or a GPU.

In the partial result, the five LVDS pairs are routed with the width for 100 ohm (0.119 mm). They are coupled on
53 % to 89 % of their length. The two tracks of a pair differ by up to 11.6 mm in length, and KiCad reports 8 skew
errors. So the pairs need work by hand even when the board is complete.
