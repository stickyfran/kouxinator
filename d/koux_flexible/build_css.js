const postcss = require('postcss');
const fs = require('fs');

const css = fs.readFileSync('static/css/styles.css', 'utf8');
const plugins = [
  require('@tailwindcss/postcss'),
  require('postcss-simple-vars'),
  require('postcss-nested'),
  require('cssnano')({ preset: 'default' })
];

postcss(plugins)
  .process(css, { from: 'static/css/styles.css', to: 'static/css/output.css' })
  .then(result => {
    fs.writeFileSync('static/css/output.css', result.css);
    console.log('SUCCESS: ' + result.css.length + ' bytes written to static/css/output.css');
  })
  .catch(err => {
    console.error('ERROR:', err.message);
    process.exit(1);
  });
