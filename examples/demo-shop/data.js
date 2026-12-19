window.PRODUCTS=[
 {id:"laptop-pro-14",name:"Laptop Pro 14",price:999,emoji:"💻",bg:"#e9e4ff",blurb:"14-inch laptop, 16 GB RAM, all-day battery."},
 {id:"laptop-air-13",name:"Laptop Air 13",price:749,emoji:"🖥️",bg:"#e0f2ff",blurb:"Thin and light 13-inch laptop."},
 {id:"laptop-stand",name:"Laptop Stand",price:39,emoji:"📐",bg:"#e6f7ec",blurb:"Aluminium stand, folds flat."},
 {id:"usb-c-hub",name:"USB-C Hub",price:49,emoji:"🔌",bg:"#fff2dc",blurb:"7 ports, 4K HDMI, 100 W pass-through."},
 {id:"wireless-mouse",name:"Wireless Mouse",price:29,emoji:"🖱️",bg:"#ffe7ee",blurb:"Silent clicks, 12-month battery."},
 {id:"mech-keyboard",name:"Mechanical Keyboard",price:89,emoji:"⌨️",bg:"#eceff4",blurb:"Hot-swappable switches."}
];
window.cart=()=>JSON.parse(localStorage.getItem("cart")||"[]");
window.shell=(active)=>{document.getElementById("hdr").innerHTML=`<div class="bar"><a class="logo" href="index.html">relax<b>shop</b></a><nav><a href="index.html">Home</a><a href="signup.html">Newsletter</a><a href="cart.html">Cart (${cart().length})</a></nav></div>`};
