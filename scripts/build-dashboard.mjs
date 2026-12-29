import {build} from 'esbuild';
await build({
  entryPoints:['src/dashboard.jsx'],
  bundle:true, minify:true, jsx:'automatic', legalComments:'inline',
  outfile:'agentshield/dashboard/harbor.js',
  plugins:[{
    name:'use-local-inter',
    setup(builder) {
      // Harbor uses the dashboard's existing local Inter font.
      builder.onResolve({filter:/^@astryxdesign\/theme-neutral\/fonts\.css$/},()=>({path:'fonts',namespace:'local'}));
      builder.onLoad({filter:/.*/,namespace:'local'},()=>({contents:'',loader:'css'}));
    }
  }]
});

// The two static clients use the same compiled theme without a React runtime.
await build({
  stdin: {contents:'@import "./src/themes/harbor/harbor.css"; @import "./src/glass.css";',
    loader:'css',resolveDir:process.cwd()},
  bundle:true,minify:true,outfile:'agentshield/site/harbor-surface.css'
});
const {copyFile} = await import('node:fs/promises');
await copyFile('agentshield/site/harbor-surface.css','agentshield/enterprise_ui/harbor-surface.css');
