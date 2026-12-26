// The sha256 of every runner file and lock file of this release (TRDD-TV5SXWG6). ub-mode.mjs compares the files with it before it
// starts one, because an edited runner file changes the next verdict and nothing else would say so. It catches a careless
// edit; whoever edits on purpose can edit this list too. tests/mod/runner-sums.test.mjs fails when a file changed and this did not.
export const RUNNER_SUMS = Object.freeze({
  'scripts/__init__.py': '1411824deaf07506a5dc9ec0028959b75f0ca28c3b86fc6c9676fe54168cde91',
  'scripts/ub_gates/adapter.py': '9a183df46bf79dd93eec259788adb2614351560d9cdc72b61c67bc1fc60ce8ee',
  'scripts/ub_gates/classify.py': '25b9c96abb8c7596112d15889bd99f5377c6d9a2e2f47f7a084eb7b2230a0290',
  'scripts/ub_gates/collector.py': 'a717394e041e433d8c43b9c1f1b13a2369c7be4b78164713f0673a3eb5c43035',
  'scripts/ub_gates/edn.py': '93dd71ae15132fc260cb22ccd918d2dd8702b9bacd4d0f0c3eea51786e2bf7e7',
  'scripts/ub_gates/fresh.py': '8b18905c4388b4dcb89996109495b7ca3462a028b4063943508e81120b386551',
  'scripts/ub_gates/gate1.py': 'bcfd64cb596dc5ff0e1083887e2d57faefb9dd138fa657660ff49b5311f85b19',
  'scripts/ub_gates/gate2.py': '0659edccc6edd6a04c01c12b4171cb60a2a9d8bd2dcab8531a1eb14c4af348bd',
  'scripts/ub_gates/gate3.py': '4257ee99d1d152957879e8ef1d1c7ffb7654b4ef492436284e1cd09ae952719b',
  'scripts/ub_gates/lcov.py': 'b8be0cd48679d36c0a5d13bb83e7fcf01537323a9ddd20d13a1f1dd9bcd2863a',
  'scripts/ub_gates/manifest.py': 'ec3d9586f166f16ef226e0e9c5c61e6cc737bb275508e21ca633c6460057e0b7',
  'scripts/ub_gates/preflight.py': '32f0ee1e8291129661db025454ef2b8e14d1094da33763011dbeeff0fbb06c54',
  'scripts/ub_gates/setup_tools.py': '2c898c076da316b06a9bc8b82e38b83260d4134b21552ec938abe82e984e297b',
  'scripts/ub_gates/start_setup.py': '9629ee6c12b679654a45ad138b5f23b5e775044dc8d3d323d0a41fc4b2b0a5df',
  'scripts/ub_gates/toolside.py': '9cc918acbaf7e8611b1f18396075b33fd27da2a63054d9f7933b7e5c3be3b3ac',
  'scripts/ub_gates/verdict.py': 'f3ba405ce3d36991bf5e9e7f6aedce63a84ca439f6e30f48e92e7ba4ddd064a5',
  'scripts/ub_gates/workcopy.py': '58f3025333be39435f74967a8a456b299ccd4ad27363513ec3722e5dff3be69c',
  'tools/lock/grammar.lock.json': '8fbfa7577e1199f416578bcfaabe6043199bb93ef58a6a2e2a207ffe27f2d9eb',
  'tools/lock/requirements.lock': '01e75a5e411332ba6297f4ae7a8cc00dab2484d5724bee742165d949a53968b2',
})
